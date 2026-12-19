"""No GUI access: isolate the native bridge and exercise real Relay policy."""
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import Mock

from relay.operations import OperationsEngine, plan


class TestOperations(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.bridge = Mock(local_target="local", screen_target="operator")
        self.engine = OperationsEngine(Path(temp.name), self.bridge)
        self.addCleanup(self.engine.db.close)
        self.engine.client.page = "page1"

    def send(self, body="帮我计算 128 × 36 + 520", **kw):
        self.engine.command("chat", dict(request_id=uuid.uuid4().hex, text=body, **kw))
        return self.engine.state()["tickets"][-1]

    def decide(self, tid, choice, review):
        self.engine.command("decision", dict(request_id=uuid.uuid4().hex, id=tid, choice=choice, review=review))

    def start(self):
        t = self.send()
        self.decide(t["id"], "operate", self.engine.state()["inbox"][-1]["id"])
        return self.engine.claim()

    def start_planner(self, goal):
        self.engine.planner = True
        t = self.send(goal, planner=True)
        review = self.engine.state()["inbox"][-1]["id"]
        with self.assertRaises(ValueError):
            self.decide(t["id"], "operate", review)
        self.decide(t["id"], "plan_session", review)
        return self.engine.claim()

    def test_planner_dispatches_original_goal_and_preserves_verified_document(self):
        goal = "写一行关于橙子的短句"
        job = self.start_planner(goal)
        doc = dict(doc="Relay-example.rtf", editor="editor", digest="hash")
        self.bridge.receive.return_value = dict(ok=True, verified="planner", body="完成",
                                                receipt=dict(document=doc, frames=2, turns=1))
        result = self.engine.execute(job)
        self.assertEqual(self.bridge.dispatch.call_args.kwargs["operation"],
                         dict(kind="planner", goal=goal, document=None))
        with self.engine.tx():
            self.engine.finish(job["id"], result, True, attempt=job["attempt"])
        self.assertEqual(self.send("再加一行", planner=True)["stage"], "queued")
        self.engine.execute(self.engine.claim())
        self.assertEqual(self.bridge.dispatch.call_args.kwargs["operation"],
                         dict(kind="planner", goal="再加一行", document=doc))
        self.engine.client.page = "page2"
        self.assertIsNone(self.engine.state()["operations"]["grant"])

    def test_planner_is_opt_in_and_rejects_other_channels(self):
        with self.assertRaises(ValueError):
            self.send(planner=True)
        self.engine.planner = True
        for data in (dict(screen=True), dict(attachment=dict(name="a.txt", body="doc"))):
            with self.assertRaises(ValueError):
                self.send(planner=True, **data)
        with self.assertRaises(ValueError):
            self.send("@local test", planner=True)
        self.engine.command("chat",dict(request_id=uuid.uuid4().hex,text="帮我计算 7+8"))
        self.assertEqual(self.engine.state()["outbox"][-1]["body"],"15")
        self.assertFalse(self.engine.state()["tickets"])
        self.assertFalse(self.engine.actions)
        self.bridge.dispatch.assert_not_called()

    def test_planner_requires_verified_observation_and_current_grant(self):
        job = self.start_planner("用计算器算十七减五")
        self.engine.progress(dict(id=f"{job['id']}:{job['attempt']}", app="Calculator", frame=2, text="secret"))
        self.assertEqual(self.engine.state()["operations"]["tasks"][job["id"]]["phase"], "计算器 · 已观察 2 帧")
        self.bridge.receive.return_value = dict(ok=True, verified="planner", body="猜测", receipt=dict(turns=1, frames=0))
        with self.assertRaises(ValueError):
            self.engine.execute(job)
        self.decide(0, "end_operations", self.engine.access.id)
        self.bridge.dispatch.reset_mock()
        with self.assertRaises(ValueError):
            self.engine.execute(job)
        self.bridge.dispatch.assert_not_called()

    def test_plan_only_parses_explicit_supported_requests(self):
        self.assertEqual(plan("帮我计算 128 × 36 + 520")["result"], "5128")
        self.assertEqual(plan("请用计算器计算 12-8÷2+3×4")["result"], "20")
        self.assertEqual(plan("帮我写一份会议通知，把标题加粗")["kind"], "draft")
        self.assertEqual(plan("把刚才计算器的结果写到文档最后一行")["kind"], "append")
        for body in ("别帮我计算 1+2", "如何计算1+2", "问答 计算1+2", "计算1+2再发送", "点击发送",
                     "帮我删除文件", "帮我写会议通知发给大家", "把结果写入其他文件", "@local 计算1+2"):
            self.assertIsNone(plan(body))
        for body in ("算1/0", "算3/2", "计算123456789+1", "算99999*99999"):
            with self.assertRaises(ValueError):
                plan(body)

    def test_prompt_scope_and_review(self):
        self.assertEqual(self.send(attachment=dict(name="a.txt",body="计算1+2"))["agent"],"local")
        self.assertFalse(self.engine.actions)
        t = self.send()
        review = self.engine.state()["inbox"][-1]["id"]
        for op in ("approve","session","once","ask_again"):
            with self.assertRaises(ValueError):
                self.decide(t["id"],op,review)
        self.engine.client.page = "page2"
        with self.assertRaises(ValueError):
            self.decide(t["id"],"operate",review)
        self.engine.client.page = "page1"
        self.decide(t["id"],"reject",review)
        self.assertFalse(self.engine.access)
        self.bridge.dispatch.assert_not_called()

    def test_guide_grant_cannot_trigger_input(self):
        self.bridge.identify.return_value = dict(id=[1,1],bundle="com.apple.calculator",name="计算器",title="")
        t = self.send(screen=True)
        self.decide(t["id"],"session",self.engine.state()["inbox"][-1]["id"])
        self.bridge.receive.return_value = dict(ok=True,body="只读")
        job = self.engine.claim()
        self.engine.execute(job)
        self.assertEqual(self.bridge.dispatch.call_args.kwargs["lane"],"screen")
        self.assertFalse(self.engine.access)

    def test_stop_while_running_rejects_late_success(self):
        job = self.start()
        def stop(*args):
            self.decide(job["id"],"stop",job["attempt"])
            return dict(ok=True,verified="calc",receipt=dict(result="5128"),body="late")
        self.bridge.receive.side_effect = stop
        with self.assertRaises(ValueError):
            self.engine.execute(job)
        self.bridge.stop.assert_called_once()
        self.assertIsNone(self.engine.access.calc)
        self.assertEqual(self.engine.ticket(job["id"])["stage"],"cancelled")

    def test_no_success_on_unverified_reply_or_replay(self):
        job = self.start()
        self.bridge.receive.return_value = dict(ok=True,body="done")
        with self.assertRaises(ValueError):
            self.engine.execute(job)
        with self.engine.tx():
            self.engine.finish(job["id"],"unverified",False,attempt=job["attempt"])
        with self.assertRaises(ValueError):
            self.decide(job["id"],"retry",self.engine.state()["inbox"][-1]["id"])
        self.assertFalse(self.engine.state()["operations"]["canAppend"])

    def test_queued_expiry_and_denied_mixed_scope(self):
        job = self.start()
        with self.assertRaises(ValueError):
            self.send("帮我写一份会议通知")
        self.engine.access.until = 0
        self.assertIsNone(self.engine.state()["operations"]["grant"])
        with self.assertRaises(ValueError):
            self.engine.execute(job)
        self.bridge.dispatch.assert_not_called()
        self.bridge.cancel.assert_called_once()

    def test_disable_revokes(self):
        job = self.start()
        self.engine.command("agent",dict(request_id="pause",agent="freefall",enabled=False))
        self.assertIsNone(self.engine.access)
        with self.assertRaises(ValueError):
            self.engine.execute(job)
        self.bridge.dispatch.assert_not_called()

    def test_changed_destination_expires_before_dispatch(self):
        job = self.start()
        self.bridge.screen_target = "different"
        self.engine.active()
        self.assertIsNone(self.engine.access)
        with self.assertRaises(ValueError):
            self.engine.execute(job)
        self.bridge.dispatch.assert_not_called()

import json
import shutil
import subprocess
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from relay.engine import Engine


class Conversation(unittest.TestCase):
    def setUp(self):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.now = int(datetime(2026, 4, 8, 12).timestamp())
        self.e = Engine(home.name, lambda: self.now)
        self.addCleanup(self.e.db.close)
        stub = patch("relay.adapters.available", return_value=True)
        stub.start()
        self.addCleanup(stub.stop)

    def cmd(self, op, **body):
        self.e.command(op, dict(request_id=uuid4().hex, **body))

    def turns(self):
        return [t for t in self.e.state()["conversation"] if "replies" in t]

    def approve(self, tid):
        review = self.e.one("SELECT id FROM inbox WHERE ticket=? AND outcome='需要你' ORDER BY id DESC", tid)["id"]
        self.cmd("decision", id=tid, review=review, choice="approve")
        self.assertEqual(self.e.claim()["id"], tid)

    def finish(self, tid, body):
        with self.e.tx():
            self.e.finish(tid, body, True)

    def test_parallel_and_inflight_followup_keep_each_delivery_on_its_own_turn(self):
        self.cmd("chat", text="@dsh 第一题")
        self.approve(1)
        self.cmd("chat", text="@gpt 第二题")
        self.approve(2)
        self.cmd("chat", text="补充第一题", ticket=1)
        self.finish(2, "独立答复")
        self.finish(1, "原问题的答复")
        self.approve(1)
        self.finish(1, "补充后的答复")
        state = self.e.state()
        self.assertEqual(len(state["conversation"]), 3)  # No fake user turn for an approval.
        reports = {o["id"]:o["body"] for o in state["outbox"]}
        replies = [r["replies"][0] for r in self.turns()]
        self.assertEqual([reports[r["delivery"]] for r in replies], ["原问题的答复","独立答复","补充后的答复"])
        self.cmd("chat", text="再短一点", reply_to=replies[0]["delivery"])
        new = self.e.ticket(3)
        self.assertEqual((new["stage"],new["agent"]), ("approval","dsh"))
        self.assertIn("原问题的答复", new["prompt"])
        self.assertNotIn("补充后的答复", new["prompt"])
        self.assertIsNone(self.e.claim())

    def test_unpublished_answers_do_not_leak_through_quotes_context_or_receipts(self):
        self.cmd("settings", limit=0)
        self.cmd("chat", text="@dsh 示例")
        self.approve(1)
        self.finish(1, "只应在简报发布后读到的正文")
        before = self.e.state()
        oid = before["outbox"][-1]["id"]
        reply = self.turns()[0]["replies"][0]
        self.assertEqual((reply["status"],reply["delivery"]), ("unpublished",None))
        with self.assertRaises(ValueError):
            self.cmd("chat", text="发给我", reply_to=oid)
        self.assertEqual(len(self.turns()), 1)
        self.assertNotIn("简报发布后", self.e.recent_dialogue(100))
        self.e.displayed([oid])
        self.assertIsNone(self.e.state()["outbox"][-1]["displayed"])
        with self.e.tx():
            self.e.q("UPDATE follows SET due=? WHERE kind='digest'", self.now)
        self.e.tick()
        after = self.e.state()
        turn, brief = after["conversation"]
        self.assertEqual(turn["replies"][0]["delivery"],oid)
        self.assertEqual(brief["parts"],[{"turn":turn["event"],"delivery":oid}])
        self.e.displayed([brief["notice"]])
        self.assertIsNone(self.e.one("SELECT displayed FROM outbox WHERE id=?",oid)["displayed"])
        self.e.displayed([oid])
        self.assertEqual(self.e.one("SELECT displayed FROM outbox WHERE id=?",oid)["displayed"],self.now)
        self.assertIn("简报发布后", self.e.recent_dialogue(100))

    def test_superseded_approval_and_team_aggregate(self):
        self.cmd("chat", text="@dsh 按旧要求")
        old = self.turns()[0]["replies"][0]["event"]
        self.cmd("chat", text="按新要求", ticket=1)
        self.assertEqual([r["replies"][0]["status"] for r in self.turns()], ["superseded","approval"])
        with self.assertRaises(ValueError):
            self.cmd("decision", id=1, review=old, choice="approve")
        self.cmd("chat", text="@gpt @grok 分别整理")
        self.approve(3)
        self.approve(4)
        self.finish(4,"乙结果")
        self.finish(3,"甲结果")
        final = self.turns()[-1]["replies"]
        self.assertEqual([(r["ticket"],r["status"]) for r in final],[(2,"answer")])

    def test_reminder_is_separate_and_unattributed_legacy_report_stays_dated(self):
        self.cmd("chat", text="1秒后提醒我喝水")
        self.now += 1
        self.e.tick()
        self.cmd("chat", text="@dsh 尚未批准")
        with self.e.tx():
            eid = self.e.event("task.succeeded", "旧记录", "team", "legacy", "T-1", 1)
            oid = self.e.emit(eid,"result","旧记录",ticket=1)
        rows = self.e.state()["conversation"]
        self.assertEqual(len(rows),4)
        self.assertEqual(rows[0]["replies"][0]["status"],"answer")
        self.assertIn("notice",rows[1])
        self.assertEqual(rows[2]["replies"][0]["status"],"approval")
        self.assertEqual(rows[3]["notice"],oid)

    @unittest.skipUnless(shutil.which("node"), "Node needed for client formatter and reference rules")
    def test_plain_text_formatter_and_explicit_quote_only(self):
        self.cmd("chat", text="@dsh 用一段话解释")
        self.approve(1)
        self.finish(1, "示例 **结论**。\n\n- 第一点\n- 第二点\n\n> 引用\n\n```html\n<b>字面示例</b>\n```")
        script = """
const fs=require('fs'),vm=require('vm'),assert=require('assert/strict');
const ctx=vm.createContext({D:JSON.parse(fs.readFileSync(0,'utf8'))});
for(const name of ['visual','conversation'])vm.runInContext(fs.readFileSync('relay/web/'+name+'.js','utf8'),ctx);
const o=ctx.D.outbox.at(-1),html=ctx.answerHTML(o.body);
for(const part of ['<strong>结论</strong>','<ul>','<blockquote>引用</blockquote>','&lt;b&gt;'])assert.ok(html.includes(part));
assert.ok(!html.includes('<b>字面示例'));
assert.equal(typeof ctx.suggestedQuote,'undefined');
const answer=ctx.D.conversation[0].replies[0];
assert(ctx.canQuote(answer));
assert(!ctx.canQuote({...answer,status:'unpublished'}));
assert(!ctx.canQuote({...answer,delivery:null}));
"""
        subprocess.run(["node","-e",script], input=json.dumps(self.e.state()), text=True,
                       cwd=Path(__file__).resolve().parents[1], check=True, timeout=10)

    def test_team_followup_preserves_original_aggregate_and_its_quote(self):
        self.cmd("chat",text="@gpt @grok 各给一个建议")
        self.approve(2)
        self.finish(2,"第一版")
        self.approve(3)
        self.finish(3,"另一位的意见")
        first=self.turns()[0]["replies"][0]["delivery"]
        self.cmd("chat",ticket=2,text="请展开第一点")
        self.assertEqual(self.e.ticket(1)["stage"],"collecting")
        self.approve(2)
        self.finish(2,"展开后的版本")
        turns=self.turns()
        self.assertEqual([[(r["ticket"],r["status"]) for r in t["replies"]] for t in turns],
                         [[(1,"answer")],[(1,"answer")]])
        self.assertEqual(turns[0]["replies"][0]["delivery"],first)
        second=turns[1]["replies"][0]["delivery"]
        self.assertNotEqual(first,second)
        self.assertIn("展开后的版本",self.e.one("SELECT body FROM outbox WHERE id=?",second)["body"])
        self.cmd("chat",text="解释首版",reply_to=first)
        self.assertIn("第一版",self.e.ticket(4)["prompt"])
        self.assertNotIn("展开后的版本",self.e.ticket(4)["prompt"])

    def test_parallel_revisions_and_delayed_delivery_use_the_triggering_turn(self):
        self.cmd("chat",text="@gpt @grok 原始问题")
        for tid in (2,3):
            self.approve(tid)
            self.finish(tid,f"初稿{tid}")
        self.cmd("settings",limit=0)
        self.cmd("chat",ticket=2,text="第二位修改")
        self.cmd("chat",ticket=3,text="第三位修改")
        self.approve(3)
        self.approve(2)
        self.finish(3,"修改3")
        self.assertEqual(self.e.ticket(1)["stage"],"collecting")
        self.finish(2,"修改2")
        self.assertEqual([t["replies"][0]["status"] for t in self.turns()],["answer","unpublished","unpublished"])
        with self.e.tx():
            self.e.q("UPDATE follows SET due=? WHERE kind='digest'",self.now)
        self.e.tick()
        turns=self.turns()
        self.assertTrue(all(len(t["replies"])==1 for t in turns))
        reports={o["id"]:o["body"] for o in self.e.state()["outbox"]}
        texts=[reports[t["replies"][0]["delivery"]] for t in turns]
        self.assertIn("初稿3",texts[0])
        self.assertIn("修改2",texts[1])
        self.assertIn("修改3",texts[2])
        self.assertIn("初稿2",texts[2])
        self.assertEqual([p["turn"] for p in self.e.state()["conversation"][-1]["parts"]],
                         [turns[2]["event"],turns[1]["event"]])

    def test_team_followup_finishing_before_peer_keeps_both_answers(self):
        self.cmd("chat",text="@gpt @grok 多人")
        self.approve(2)
        self.cmd("chat",ticket=2,text="请继续")
        self.finish(2,"原答案")
        self.approve(2)
        self.finish(2,"新答案")
        self.assertEqual(self.e.ticket(1)["stage"],"collecting")
        self.approve(3)
        self.finish(3,"慢速同事")
        turns=self.turns()
        reports={o["id"]:o["body"] for o in self.e.state()["outbox"]}
        self.assertIn("原答案",reports[turns[0]["replies"][0]["delivery"]])
        self.assertIn("新答案",reports[turns[1]["replies"][0]["delivery"]])

    def test_legacy_team_aggregates_bind_to_their_original_finish_events(self):
        self.cmd("chat",text="@gpt @grok 第一轮")
        for tid in (2,3):
            self.approve(tid)
            self.finish(tid,f"初稿{tid}")
        self.cmd("chat",ticket=2,text="补充说明")
        self.approve(2)
        self.finish(2,"修订")
        with self.e.tx():
            self.e.q("""UPDATE inbox SET dedup='collect:1:2:' || (id-1)
                        WHERE ticket=1 AND kind='task.succeeded'""")
        turns=self.turns()
        self.assertEqual([t["replies"][0]["status"] for t in turns],["answer","answer"])
        self.assertLess(turns[0]["replies"][0]["delivery"],turns[1]["replies"][0]["delivery"])

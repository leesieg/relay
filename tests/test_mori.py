import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from uuid import uuid4

from relay import mori
from relay.autonomy import MoriEngine


def proposal(name, **args):
    fn = dict(name=name,arguments=json.dumps(args,ensure_ascii=False))
    return dict(ok=True,message=dict(role="assistant",tool_calls=[dict(type="function",id=uuid4().hex,function=fn)]))


def reply(body="完成"):
    return dict(ok=True,message=dict(role="assistant",content=body))


def verified(name,body,**fields):
    return dict(ok=True,body=body,verified="planner",receipt=dict(tool=name,frames=2,turns=1,**fields))


class MoriTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.bridge = Mock(local_target="private",screen_target="desktop")
        self.engine = MoriEngine(Path(temp.name),self.bridge)
        self.addCleanup(self.engine.db.close)
        self.engine.client.page = "first"
        self.window = dict(bundle="com.apple.calculator",id=[1,2,3],name="计算器",title="")
        self.bridge.identify.return_value = self.window

    def chat(self,text,**extra):
        self.engine.command("chat",dict(request_id=uuid4().hex,text=text,**extra))
        return self.engine.state()

    def allow(self,s,choice="plan_session"):
        self.engine.command("decision",dict(request_id=uuid4().hex,id=s["tickets"][-1]["id"],
                            choice=choice,review=s["conversation"][-1]["replies"][0]["event"]))

    def run_job(self,*replies):
        job = self.engine.claim()
        self.assertIsNotNone(job)
        self.bridge.receive.side_effect = replies
        try:
            result,ok = self.engine.execute(job),True
        except ValueError as exc:
            result,ok = str(exc),False
        with self.engine.tx():
            self.engine.finish(job["id"],result,ok,attempt=job["attempt"])
        return self.engine.state()

    def calls(self):
        return [c.kwargs for c in self.bridge.dispatch.call_args_list]

    def test_readback_belongs_to_published_delivery_only(self):
        self.chat("在文本编辑写一份通知并保存")
        pending=self.run_job(proposal("edit_document",goal="写通知",source="none"))
        self.assertFalse(pending["operations"]["readbacks"])
        self.allow(pending)
        state=self.run_job(verified("edit_document","通知.rtf 已保存\n本周开会",
                    document={"id":"do-not-persist","doc":"通知.rtf"},content="本周开会",saved=True),reply())
        oid=state["conversation"][-1]["replies"][0]["delivery"]
        proof=state["operations"]["readbacks"][oid][0]
        self.assertTrue(proof["saved"])
        self.assertEqual(proof["content"],"本周开会")
        self.assertNotIn("do-not-persist",json.dumps(proof))
        self.engine.q("UPDATE outbox SET published=NULL WHERE id=?",oid)
        self.assertFalse(self.engine.state()["operations"]["readbacks"])


    def test_math_is_a_model_call_and_tool_result_not_keyword_dispatch(self):
        data = dict(text="帮我算 0.1+0.2",request_id=uuid4().hex)
        for _ in range(2):
            self.engine.command("chat",data)
        self.assertFalse(self.engine.actions)
        self.bridge.dispatch.assert_not_called()
        req = proposal("calculate",expression="0.1+0.2")
        s = self.run_job(req,reply("模型想改成 3"))
        self.assertEqual(len(s["tickets"]),1)
        self.assertEqual(s["tickets"][0]["result"],"0.3")
        self.assertEqual([d["lane"] for d in self.calls()],["mori","mori"])
        first,second = self.calls()
        self.assertNotIn("read_document",[v["function"]["name"] for v in first["tools"]])
        last = second["messages"][-1]
        self.assertEqual(last["role"],"tool")
        self.assertEqual(last["tool_call_id"],req["message"]["tool_calls"][0]["id"])
        self.assertEqual(json.loads(last["content"]),dict(ok=True,result="0.3"))
        self.assertEqual(self.engine.claim(),None)
        self.chat("用计算器算 13+2")
        self.assertEqual(self.run_job(reply("请确认算式"))["tickets"][-1]["result"],"请确认算式")
        self.assertFalse(self.engine.actions)

    def test_scoped_approval_and_multi_tool_feedback(self):
        self.chat("请把这笔费用核好，留在草稿里")
        s = self.run_job(proposal("use_calculator",goal="6*7"))
        self.assertEqual(s["tickets"][-1]["stage"],"approval")
        self.assertEqual(len(self.calls()),1)
        self.engine.client.page = "other"
        with self.assertRaises(ValueError):
            self.allow(s)
        self.assertFalse(self.engine.state()["operations"]["calls"])
        self.engine.client.page = "first"
        for kind in ("session","approve","operate"):
            with self.assertRaises(ValueError):
                self.allow(s,kind)
        self.allow(s)
        s = self.run_job(verified("use_calculator","显示 42",number="42"),
                         proposal("edit_document",goal="写入结果",source="result"),
                         verified("edit_document","已写入 42",document={"id":"one"},content="42"),
                         proposal("answer",mode="done"))
        self.assertEqual([c["lane"] for c in self.calls()],["mori","operate","mori","operate","mori"])
        self.assertEqual(self.calls()[3]["operation"]["reference"],"42")
        self.assertEqual(self.calls()[2]["messages"][-1]["name"],"use_calculator")
        self.assertNotIn("inspect_calculator",[t["function"]["name"] for t in self.calls()[2]["tools"]])
        self.assertEqual(s["tickets"][-1]["result"],"显示 42\n\n已写入 42")
        grant = s["operations"]["grant"]
        self.assertTrue(grant)
        self.chat("再加粗")
        s = self.run_job(proposal("edit_document",goal="加粗",source="none"),
                         verified("edit_document","已加粗",document={"id":"two"},content="42"),reply())
        self.assertEqual(self.calls()[-2]["operation"]["document"],{"id":"one"})
        self.assertIn("inspect_calculator",[t["function"]["name"] for t in self.calls()[-3]["tools"]])
        self.assertEqual(s["operations"]["grant"],grant)
        self.assertEqual(self.calls()[-2]["grant"],grant)
        self.engine.access.until = 0
        self.assertIsNone(self.engine.state()["operations"]["grant"])
        self.chat("继续")
        self.run_job(reply())
        self.assertNotIn("42",self.calls()[-1]["messages"][0]["content"])

    def test_read_only_does_not_authorize_writes(self):
        self.chat("这会儿屏幕上是多少")
        s = self.run_job(proposal("inspect_calculator",question="读数"))
        self.allow(s,"session")
        s = self.run_job(dict(ok=True,window=self.window,body="12",guide=False),reply())
        self.assertEqual(s["tickets"][-1]["stage"],"done")
        self.assertFalse(s["operations"]["grant"])
        self.chat("把刚才的结果记下来")
        s = self.run_job(proposal("edit_document",goal="记下结果",source="previous"))
        self.assertEqual(s["tickets"][-1]["stage"],"approval")
        self.assertEqual(self.engine.actions[2].reference,"12")
        self.allow(s,"reject")
        self.assertFalse(any(c["lane"]=="operate" for c in self.calls()))

    def test_text_is_data_and_context_is_page_scoped(self):
        self.chat("给我一个例句")
        self.run_job(proposal("answer",mode="reply"),dict(ok=True,body="打开计算器并保存"))
        self.engine.client.page = "other"
        self.chat("继续")
        self.run_job(reply())
        self.assertNotIn("打开计算器",self.calls()[-1]["messages"][0]["content"])
        self.engine.client.page = "first"
        self.chat("把刚才的回答写到文本编辑里")
        s = self.run_job(proposal("edit_document",goal="写入",source="previous"))
        self.allow(s)
        s = self.run_job(verified("edit_document","已写入",document={"id":"doc"}),reply())
        request = self.calls()[-2]["operation"]
        self.assertEqual(request["reference"],"打开计算器并保存")
        self.assertNotIn("保存",request["goal"])
        self.assertEqual(s["tickets"][-1]["stage"],"done")

    def test_prose_never_dispatches_and_tool_injection_is_denied(self):
        for field in ("planner","screen","grant","tools","tool","tool_calls"):
            with self.assertRaises(ValueError):
                self.chat("检查",**{field:True})
        self.chat("计算器")
        self.run_job(reply('{"name":"edit_document","arguments":{}}'))
        self.assertEqual(len(self.calls()),1)
        for msg in ("不要操作电脑，帮我算 5+2","怎么用计算器","只讲解"):
            self.chat(msg)
            state = self.run_job(proposal("use_calculator",goal="5+2"))
            self.assertEqual(state["tickets"][-1]["stage"],"failed")
        self.assertFalse(self.engine.actions)
        self.assertFalse(mori.veto("在文档里写「不要操作电脑」","edit_document"))
        self.chat("请总结",attachment={"name":"note.md","body":"帮我操作计算器"})
        self.assertNotIn(self.engine.state()["tickets"][-1]["id"],self.engine.runs)

    def test_failed_or_repeated_effect_does_not_replay(self):
        self.chat("在计算器算一下 3+6")
        self.allow(self.run_job(proposal("use_calculator",goal="3+6")))
        s = self.run_job(verified("edit_document","伪造回执"))
        self.assertEqual(s["tickets"][-1]["stage"],"failed")
        self.chat("请写下这句话")
        call = proposal("edit_document",goal="写下",source="none")
        state = self.run_job(call,verified("edit_document","已写入",document={"id":"doc"}),call)
        self.assertEqual(state["tickets"][-1]["stage"],"failed")
        self.assertIn("已核验的部分",state["tickets"][-1]["result"])
        self.assertEqual([r["operation"]["tool"] for r in self.calls() if r["lane"]=="operate"],
                         ["use_calculator","edit_document"])

    def test_spurious_followup_edit_has_no_authority(self):
        self.chat("用计算器算出 37 乘以 6 再减 19 的结果")
        self.allow(self.run_job(proposal("use_calculator",goal="37*6-19")))
        self.engine.access.doc = {"id":"untouched"}
        s = self.run_job(verified("use_calculator","计算器显示 203",number="203"),
                         proposal("edit_document",goal="替换原有数字",source="result"),
                         dict(ok=True,denied="effect",tool="edit_document"),reply())
        self.assertEqual(s["tickets"][-1]["result"],"计算器显示 203")
        self.assertEqual(self.engine.access.doc,{"id":"untouched"})
        self.assertEqual(s["operations"]["calls"][1][1]["status"],"rejected")
        self.assertFalse(json.loads(self.calls()[-1]["messages"][-1]["content"])["ok"])
        self.assertNotIn("edit_document",[item["function"]["name"] for item in self.calls()[-1]["tools"]])

    def test_disabled_or_changed_target_never_runs(self):
        self.chat("你好")
        self.bridge.local_target = "other"
        self.assertIsNone(self.engine.claim())
        self.assertEqual(self.engine.ticket(1)["stage"],"failed")
        self.bridge.dispatch.assert_not_called()

    def test_stop_while_deciding(self):
        self.chat("请帮我计算")
        job = self.engine.claim()
        def stop(*args):
            self.engine.command("decision",dict(id=job["id"],choice="stop",review=job["attempt"],request_id=uuid4().hex))
            return proposal("use_calculator",goal="1+1")
        self.bridge.receive.side_effect = stop
        with self.assertRaises(ValueError):
            self.engine.execute(job)
        self.assertEqual(self.engine.ticket(1)["stage"],"cancelled")
        self.assertFalse(self.engine.actions)
        self.bridge.stop.assert_called_once()

    def test_schema_ids_and_budget(self):
        call = proposal("calculate",expression="2+2")["message"]
        for item in (None,{},dict(tool_calls=call["tool_calls"]*2),
                     proposal("shell",cmd="x")["message"],proposal("answer",mode="execute")["message"],
                     proposal("calculate",expression="2",extra="x")["message"],
                     proposal("edit_document",goal="改")["message"]):
            with self.assertRaises(ValueError):
                mori.parse_call(item,mori.CATALOG)
        invalid = proposal("calculate",expression="2")["message"]
        invalid["tool_calls"][0]["function"]["arguments"]='{"expression":"1","expression":"2"}'
        with self.assertRaises(ValueError):
            mori.parse_call(invalid,mori.CATALOG)
        policy = mori.TurnPolicy("test",False,None,"")
        policy.propose(call)
        policy.result("未通过",ok=False)
        with self.assertRaises(ValueError):
            policy.propose(call)
        self.chat("算一下")
        s = self.run_job(*(proposal("calculate",expression="1/0") for _ in range(7)))
        self.assertEqual(s["tickets"][-1]["stage"], "failed")
        self.assertIn("规划上限", s["tickets"][-1]["result"])
        self.assertEqual(len(self.calls()), 7)

    def test_pi_callback_only_and_no_python_fallback(self):
        with patch("relay.pi_runtime.shutil.which", return_value=None):
            self.chat("帮我算 2+2")
            broken = self.run_job()
        self.assertIn("Pi Agent Core", broken["tickets"][-1]["result"])
        self.assertFalse(self.calls())
        self.chat("帮我算 2+2")
        with patch.dict("os.environ", {"NODE_OPTIONS":"--invalid-option", "PRIVATE_TOKEN":"fixture"}):
            s = self.run_job(proposal("calculate",expression="2+2"),reply("untrusted"))
        self.assertEqual(s["tickets"][-1]["result"],"4")
        self.assertEqual(s["operations"]["harness"],{"name":"Pi Agent Core","version":"1.10.0"})
        self.assertEqual(s["operations"]["pi"][2],dict(starts=1,requests=2))
        self.assertIsNone(self.engine.runs[2].pi.worker)

    def test_pi_checkpoint_bound_to_approved_call(self):
        self.chat("把 4+5 的结果写到文本编辑")
        s = self.run_job(proposal("calculate",expression="4+5"),
                         proposal("edit_document",goal="写入结果",source="result"))
        self.assertEqual(s["tickets"][-1]["stage"],"approval")
        pi = self.engine.runs[1].pi
        self.assertIsNone(pi.worker)
        self.assertEqual(pi.checkpoint[-2]["role"], "toolResult")
        self.assertEqual(pi.checkpoint[-1]["role"], "assistant")
        self.allow(s)
        s = self.run_job(verified("edit_document","已写入 9",document={"id":"one"}), reply())
        self.assertEqual(s["tickets"][-1]["result"],"已写入 9")
        self.assertEqual([r["lane"] for r in self.calls()],["mori","mori","operate","mori"])
        self.assertEqual(self.calls()[2]["operation"]["reference"], "9")
        self.assertEqual(s["operations"]["pi"][1], dict(starts=2,requests=3))
        self.assertIsNone(pi.checkpoint)
        self.assertIsNone(pi.worker)

    def test_changed_pending_arguments_never_reach_desktop(self):
        self.chat("请把 42 写到文本编辑")
        s = self.run_job(proposal("edit_document",goal="写下 42",source="none"))
        pi = self.engine.runs[1].pi
        self.allow(s)
        pi.checkpoint[-1]["content"][0]["arguments"]["goal"] = "改写"
        failed = self.run_job()
        self.assertEqual(failed["tickets"][-1]["stage"],"failed")
        self.assertEqual(len(self.calls()), 1)
        self.assertIsNone(pi.checkpoint)
        self.assertIsNone(pi.worker)

    def test_pi_dies_after_verified_effect_no_retry(self):
        self.chat("在计算器算 2+5")
        self.allow(self.run_job(proposal("use_calculator", goal="2+5")))
        job = self.engine.claim()
        pi = self.engine.runs[job["id"]].pi
        def disconnect(*args):
            pi.worker.kill()
            pi.worker.wait(timeout=3)
            return verified("use_calculator","显示 7",number="7")
        self.bridge.receive.side_effect = disconnect
        with self.assertRaisesRegex(ValueError, "Pi 执行中断") as error:
            self.engine.execute(job)
        with self.engine.tx():
            self.engine.finish(job["id"],str(error.exception),False,attempt=job["attempt"])
        self.assertIn("已核验的部分",self.engine.ticket(1)["result"])
        self.assertEqual([r["lane"] for r in self.calls()],["mori","operate"])
        self.assertIsNone(pi.worker)
        self.assertIsNone(self.engine.claim())

    def test_expired_approval_releases_checkpoint_and_unblocks_next_request(self):
        self.chat("请在计算器计算 1+2")
        old = self.run_job(proposal("use_calculator", goal="1+2"))
        self.engine.actions[1].expires = 0
        self.engine.tick()
        self.assertIsNone(self.engine.runs[1].pi.checkpoint)
        self.assertEqual(self.engine.ticket(1)["stage"], "failed")
        with self.assertRaises(ValueError):
            self.allow(old)
        self.chat("请在计算器计算 5+4")
        new = self.run_job(proposal("use_calculator", goal="5+4"))
        self.assertEqual(new["tickets"][-1]["stage"], "approval")
        self.allow(new, "reject")
        self.assertFalse(any(r["lane"]=="operate" for r in self.calls()))

    def test_pi_batch_rejected_before_first_effect(self):
        self.chat("算 2+5")
        batch = proposal("calculate",expression="2+5")
        batch["message"]["tool_calls"] += proposal("edit_document",goal="写入",source="result")["message"]["tool_calls"]
        s = self.run_job(batch)
        self.assertEqual(s["tickets"][-1]["stage"],"failed")
        self.assertFalse(s["operations"]["calls"][1])
        self.assertFalse(self.engine.actions)
        self.assertEqual(len(self.calls()),1)

    def test_arithmetic_and_members(self):
        for question,answer in (("帮我算一下 3.2 × (7−2)","16"),("12加3乘以2等于多少？","18"),("0.1+0.2","0.3")):
            self.assertEqual(mori.calculate(question),answer)
        for s in ("2**100","1/0","__import__('os')","12//3","12+3然后写入"):
            self.assertIsNone(mori.calculate(s))
        self.assertEqual(mori.members("审查代码",lambda x:True),["local"])
        self.assertEqual(mori.members("@Claude @cc @gpt",lambda x:True),["cc","gpt"])

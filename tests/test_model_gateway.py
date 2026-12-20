import base64
import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from uuid import uuid4

from relay import model_gateway as gw
from relay.autonomy import MoriEngine


def completion(content="好的",call=None):
    message = {"role":"assistant","content":content}
    if call:
        message["tool_calls"] = [dict(type="function",id="call1",function=dict(
            name=call[0],arguments=json.dumps(call[1])))]
    return dict(choices=[dict(message=message,finish_reason="tool_calls" if call else "stop")],
                usage=dict(prompt_tokens=320,completion_tokens=10))


class TurnTransportTests(unittest.TestCase):
    def connection(self):
        conn=Mock()
        conn.sock.pending.return_value=0
        resp=conn.getresponse.return_value
        resp.isclosed.return_value=True
        resp.status,resp.will_close=200,False
        resp.read.return_value=b'{}'
        return conn

    def test_reuse_is_per_invocation_provider_and_ttl(self):
        a,b,c,d=[self.connection() for _ in range(4)]
        with patch.object(gw.http.client,"HTTPSConnection",side_effect=[a,b,c,d]) as build, \
                patch.object(gw.select,"select",return_value=([],[],[])),patch.object(gw.time,"monotonic",return_value=1) as tick:
            with gw.turn_transport():
                for _ in range(2):
                    gw.post(gw.PROVIDERS["deepseek"],"test",b"")
                self.assertEqual(build.call_count,1)
                gw.post(gw.PROVIDERS["openai"],"test",b"")
                tick.return_value=16
                gw.post(gw.PROVIDERS["deepseek"],"test",b"")
                a.close.assert_called_once()
                self.assertEqual(build.call_count,3)
            b.close.assert_called_once()
            c.close.assert_called_once()
            gw.post(gw.PROVIDERS["deepseek"],"test",b"")
            d.close.assert_called_once()

    def test_failed_write_or_half_closed_connection_cannot_retry(self):
        a,b=self.connection(),self.connection()
        b.request.side_effect=OSError
        with patch.object(gw.http.client,"HTTPSConnection",side_effect=[a,b]) as build, \
                patch.object(gw.select,"select",return_value=([a.sock],[],[])),gw.turn_transport():
            gw.post(gw.PROVIDERS["deepseek"],"test",b"")
            self.assertRaisesRegex(ValueError,"未自动",gw.post,gw.PROVIDERS["deepseek"],"test",b"")
            a.close.assert_called_once()
            b.close.assert_called_once()
            self.assertEqual(build.call_count,2)
            self.assertEqual(b.request.call_count,1)


class GatewayTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.gw = gw.Gateway(self.root)
        self.bridge = Mock(local_target="local",screen_target="desktop")
        self.engine = MoriEngine(self.root/"isolated",self.bridge,gateway=self.gw)
        self.addCleanup(self.engine.db.close)
        self.engine.client.page = "first"
        self.secret = uuid4().hex
        self.data = dict(provider="deepseek",version="local",text=True,visual=False,
                         source="temporary",key=self.secret)
        self.post = self.enter_mock()

    def enter_mock(self):
        target = patch.object(gw,"post",return_value=completion())
        self.addCleanup(target.stop)
        return target.start()

    def enable(self,**extra):
        self.engine.command("model",{**self.data,**extra})
        return self.gw.current("first")

    def chat(self,task,grant=None):
        self.engine.command("chat",dict(text=task,request_id=uuid4().hex,
                             model_version=grant.version if grant else "local"))

    def work(self):
        job = self.engine.claim()
        answer = self.engine.execute(job)
        with self.engine.tx():
            self.engine.finish(job["id"],answer,True,attempt=job["attempt"])
        return self.engine.state()

    def test_isolated_turn_with_live_cloud_keeps_scope_but_never_uses_it(self):
        g=self.enable()
        self.engine.command("chat",dict(mori=True,text="只在本机想一想",request_id=uuid4().hex,
                                         isolated=True,model_version="local"))
        self.bridge.receive.return_value=dict(ok=True,message=dict(content="本机回答"))
        self.assertEqual(self.work()["tickets"][-1]["result"],"本机回答")
        self.assertIs(self.gw.current("first"),g)
        self.post.assert_not_called()

    @patch("relay.autonomy.dsh.executable",return_value="dsh")
    @patch("relay.autonomy.delegation.execute",return_value="已核对")
    def test_delivery_review_uses_approved_draft_only(self, execute, executable):
        self.chat("本机资料不能附加")
        self.bridge.receive.return_value=dict(ok=True,message=dict(content="原交付不能附加"))
        s=self.work()
        oid=s["conversation"][-1]["replies"][0]["delivery"]
        g=self.enable()
        draft="@dsh 只核对这行文字"
        def send(ref):
            return self.engine.command("chat",dict(mori=True,text=draft,request_id=uuid4().hex,
                                       review_delivery=ref,model_version=g.version))
        with self.assertRaises(ValueError):
            send(oid+1000)
        self.post.side_effect=[completion(call=("delegate_agent",dict(agent="dsh"))),completion("完成")]
        eid=send(oid)["event"]
        s=self.work()
        self.assertEqual(s["operations"]["reviewsOf"][eid],oid)
        self.assertEqual(s["tickets"][-1]["stage"],"approval")
        self.assertEqual(s["tickets"][-1]["prompt"],draft)
        self.assertNotIn("不能附加",json.dumps(json.loads(self.post.call_args.args[2]),ensure_ascii=False))
        execute.assert_not_called()
        review=s["conversation"][-1]["replies"][0]["event"]
        self.engine.command("decision",dict(request_id=uuid4().hex,id=s["tickets"][-1]["id"],choice="approve",review=review))
        self.assertEqual(self.work()["tickets"][-1]["result"],"已核对")
        self.assertEqual(execute.call_args.args[1],draft)
        self.assertEqual(execute.call_count,1)
        self.post.side_effect=[completion("声称复核完成")]
        send(oid)
        self.assertEqual(self.work()["tickets"][-1]["stage"],"failed")
        self.assertEqual(execute.call_count,1)


    def test_explicit_consent_and_endpoint_binding(self):
        for params in ({"text":False},{"text":1},{"visual":"false"},{"url":"https://invalid.local"},
                       {"version":"old"},{"provider":"custom"},{"source":"saved","provider":"openai","key":""}):
            with self.assertRaises(ValueError):
                self.enable(**params)
        cloud = self.enable()
        self.assertFalse(self.post.called)
        self.assertFalse(cloud.visual)
        self.assertIsNone(self.engine.state()["operations"]["grant"])
        self.assertNotIn(self.secret,repr(cloud))
        self.assertNotIn(self.secret,json.dumps(self.engine.state()))
        self.assertEqual(self.engine.rows("SELECT * FROM requests"),[])
        with self.assertRaises(ValueError):
            self.chat("过期版本")
        self.engine.client.page = "second"
        self.assertEqual(self.engine.state()["operations"]["model"]["version"],"local")
        with self.assertRaises(ValueError):
            self.chat("不共享",cloud)
        self.assertFalse(self.post.called)

    def test_model_key_only_for_saved_official_deepseek(self):
        f = self.root/"dsh-api.key"
        f.write_text(self.secret)
        f.chmod(0o600)
        with self.assertRaises(ValueError):
            self.enable(provider="openai",source="saved",key="")
        with patch.dict("os.environ",{"DEEPSEEK_BASE_URL":"https://invalid.example"}):
            with self.assertRaises(ValueError):
                self.enable(source="saved",key="")
        self.assertEqual(self.enable(source="saved",key="").key,self.secret)

    def test_native_loop_and_usage(self):
        g = self.enable(provider="openai")
        self.post.side_effect = [completion(call=("calculate",dict(expression="12*3"))),completion("36")]
        self.chat("12*3",g)
        s = self.work()
        self.assertEqual(s["tickets"][-1]["result"],"36")
        self.assertEqual(s["operations"]["usage"][1]["requests"],2)
        self.assertEqual(g.charged,1440)
        provider,key,body = self.post.call_args.args
        self.assertEqual(provider.host,"api.openai.com")
        self.assertEqual(key,self.secret)
        req = json.loads(body)
        self.assertFalse(req["parallel_tool_calls"])
        self.assertFalse(req["store"])
        self.assertEqual(req["messages"][-1]["tool_call_id"],"call1")
        self.assertNotIn(self.secret,json.dumps(s))
        self.bridge.dispatch.assert_not_called()

    def test_text_only_does_not_forward_screen_or_old_history(self):
        self.chat("hidden before")
        self.bridge.receive.return_value = dict(ok=True,message=dict(content="sensitive_history"))
        self.work()
        g = self.enable()
        self.post.side_effect = [completion(call=("use_calculator",dict(goal="27+3"))),
                                 completion("处理完毕"),completion("好的")]
        self.chat("请用计算器算 27+3",g)
        s = self.work()
        self.assertEqual(s["tickets"][-1]["stage"],"approval")
        self.engine.command("decision",dict(request_id=uuid4().hex,id=2,choice="plan_session",
                            review=s["conversation"][-1]["replies"][0]["event"]))
        self.bridge.receive.return_value = dict(ok=True,body="private_result",verified="planner",
            receipt=dict(tool="use_calculator",turns=1,frames=2,number="sensitive_number"))
        self.assertEqual(self.work()["tickets"][-1]["result"],"private_result")
        self.assertNotIn("route",self.bridge.dispatch.call_args.kwargs)
        self.chat("接着解释",g)
        self.work()
        body = b"\n".join(c.args[-1] for c in self.post.call_args_list)
        for raw in (b"sensitive_number",b"private_result",b"sensitive_history",b"hidden before",b"image_url"):
            self.assertNotIn(raw,body)
        self.assertEqual(g.requests,3)

    def test_authorization_cancel_expiry_and_late_result(self):
        cloud = self.enable()
        self.chat("等一下",cloud)
        self.post.return_value = completion(call=("edit_document",dict(goal="写字",source="none")))
        self.assertEqual(self.work()["tickets"][-1]["stage"],"approval")
        self.engine.command("model",dict(provider="local",version=cloud.version))
        self.assertFalse(cloud.key)
        self.assertEqual(self.engine.ticket(1)["stage"],"cancelled")
        new = self.enable()
        self.chat("新一轮",new)
        def revoke(*args):
            self.engine.command("model",dict(provider="local",version=new.version))
            return completion(call=("edit_document",dict(goal="写",source="none")))
        self.post.side_effect = revoke
        with self.assertRaises(ValueError):
            self.work()
        self.assertEqual(self.engine.ticket(2)["stage"],"cancelled")
        self.assertEqual(new.charged,320*2+10*8)
        self.assertNotIn(2,self.engine.actions)
        self.bridge.dispatch.assert_not_called()
        latest = self.enable()
        latest.until=0
        with self.assertRaises(ValueError):
            self.chat("过期消息",latest)
        self.assertFalse(latest.key)

    def test_optional_fallback_only_before_any_request_and_scoped_to_text(self):
        for params in (dict(fallback=1),dict(fallback=True,visual=True)):
            self.assertRaises(ValueError,self.enable,**params)
        grant=self.enable(fallback=True)
        grant.charged=grant.provider.limit
        self.chat("算一下 10+6",grant)
        self.bridge.receive.side_effect=[dict(ok=True,message=completion(call=("calculate",dict(expression="10+6")))["choices"][0]["message"]),
                                         dict(ok=True,message=dict(role="assistant",content="16"))]
        state=self.work()
        self.assertIn("16",state["tickets"][-1]["result"])
        self.post.assert_not_called()
        self.assertEqual(grant.requests,0)
        self.assertTrue(state["operations"]["usage"][1]["fallback"])
        self.assertIsNone(state["operations"]["usage"][1]["currency"])
        for c in self.bridge.dispatch.call_args_list:
            self.assertTrue(all(t["function"]["name"] in ("answer","calculate") for t in c.kwargs["tools"]))

    def test_optional_fallback_never_after_first_request_or_network_error(self):
        for case in ("timeout","next"):
            g=self.enable(version=self.gw.describe("first")["version"],fallback=True)
            def provider(*args):
                if case=="timeout":
                    raise ValueError("网络中断")
                g.requests=gw.MAX_STEPS
                return completion(call=("calculate",dict(expression="3+6")))
            self.post.side_effect=provider
            self.chat("3+6",g)
            with self.assertRaisesRegex(ValueError,"网络中断|预算"):
                self.work()
            self.bridge.dispatch.assert_not_called()

    def test_no_provider_fallback_on_failure_or_budget_limit(self):
        grant = self.enable()
        grant.charged = grant.provider.limit
        self.chat("算一下",grant)
        with self.assertRaisesRegex(ValueError,"预算"):
            self.work()
        self.post.assert_not_called()
        self.bridge.dispatch.assert_not_called()

    def test_expiry_purges_idle_key_when_page_is_gone(self):
        grant = self.enable()
        self.engine.client.page = "other"
        grant.until = 0
        self.engine.tick()
        self.assertFalse(grant.key)
        self.assertNotIn("first",self.gw.access)

    def test_cloud_failure_is_not_retried_locally(self):
        grant = self.enable()
        self.post.side_effect = ValueError("unavailable")
        self.chat("请用计算器算 3+4",grant)
        with self.assertRaisesRegex(ValueError,"unavailable"):
            self.work()
        self.assertEqual(self.post.call_count,1)
        self.bridge.dispatch.assert_not_called()
        self.assertGreater(grant.charged,0)

    def test_lower_ceiling_and_no_text_only_visual_decisions(self):
        self.gw.ceiling = 1
        grant = self.enable(visual=True)
        for field in ("action","complete"):
            shape = dict(type="object",properties={field:dict(type="string")})
            data = dict(messages=[dict(role="user",content=[dict(type="text",text="Synthetic")])],
                        response_format=dict(type="json_schema",json_schema=dict(schema=shape)),max_tokens=45)
            with self.assertRaisesRegex(ValueError,"画面"):
                grant.desktop(data,gw.meter(grant),lambda:None)
        with self.assertRaisesRegex(ValueError,"预算"):
            grant.complete([],30,gw.meter(grant),lambda:None)
        self.post.assert_not_called()

    def test_visual_receipt_cannot_skip_inference(self):
        grant = self.enable(visual=True)
        self.post.return_value = completion(call=("use_calculator",dict(goal="2+8")))
        self.chat("在计算器里算2+8",grant)
        s = self.work()
        self.engine.command("decision",dict(request_id=uuid4().hex,id=1,choice="plan_session",
                    review=s["conversation"][-1]["replies"][0]["event"]))
        self.bridge.receive.return_value = dict(ok=True,body="10",verified="planner",
                        receipt=dict(tool="use_calculator",turns=1,frames=2,number="10"))
        with self.assertRaisesRegex(ValueError,"云端视觉回执"):
            self.work()
        self.assertEqual(self.post.call_count,1)

    def test_schema_and_usage_missing_fail_closed(self):
        grant = self.enable(visual=True)
        body = dict(messages=[dict(role="user",content=[dict(type="text",text="test")])],max_tokens=30,
            response_format=dict(type="json_schema",json_schema=dict(schema=dict(type="object",
              properties={"target":{"type":"string","enum":["append"]}}))))
        self.post.side_effect = [completion('{"target":"save"}'),{},completion('{"target":"append"}')]
        with self.assertRaisesRegex(ValueError,"校验"):
            grant.desktop(body,gw.meter(grant),lambda:None)
        self.assertGreater(grant.charged,0)
        with self.assertRaisesRegex(ValueError,"不完整"):
            grant.desktop(body,gw.meter(grant),lambda:None)
        grant.desktop(body,gw.meter(grant),lambda:None)
        req = json.loads(self.post.call_args.args[-1])
        self.assertEqual(req["response_format"],{"type":"json_object"})
        self.assertEqual(req["thinking"],{"type":"disabled"})

    def test_bound_proxy_only_accepts_inline_frames_and_checks_revocation(self):
        grant = self.enable(visual=True)
        meter = gw.meter(grant)
        frame = base64.b64encode(b"\xff\xd8unit-test-frame\xff\xd9").decode()
        def request(dest,token,url):
            data = dict(max_tokens=80,messages=[dict(role="user",content=[
                dict(type="image_url",image_url=dict(url=url)),dict(type="text",text="test")])])
            req = Request(dest+"/v1/chat/completions",data=json.dumps(data).encode(),
                    headers={"Authorization":"Bearer "+token,"Content-Type":"application/json"})
            with urlopen(req,timeout=3) as result:
                return json.loads(result.read())
        with gw.desktop_proxy(grant,meter,lambda:None) as route:
            self.assertNotIn(self.secret,str(route))
            url="data:image/jpeg;base64,"+frame
            with self.assertRaises(HTTPError):
                request(route["llm"],"wrong",url)
            self.post.assert_not_called()
            self.assertIn("choices",request(route["llm"],route["token"],url))
            self.assertEqual(meter["images"],1)
            self.assertNotIn(route["token"].encode(),self.post.call_args.args[-1])
        for bad in ("https://example.invalid/frame.jpg", "data:image/png;base64,"+frame):
            with self.assertRaises(ValueError):
                with gw.desktop_proxy(grant,meter,lambda:None) as route:
                    with self.assertRaises(HTTPError):
                        request(route["llm"],route["token"],bad)
        with self.assertRaises(ValueError):
            with gw.desktop_proxy(grant,meter,lambda:None) as route:
                grant.close()
                with self.assertRaises(HTTPError):
                    request(route["llm"],route["token"],url)
        self.assertEqual(self.post.call_count,1)

    def test_visual_requires_both_permissions(self):
        grant = self.enable(visual=True)
        self.post.side_effect = [completion(call=("use_calculator",dict(goal="2+8"))),
                                 completion('{"action":"keys"}'),completion('{"complete":"yes"}'),completion("done")]
        self.chat("在计算器里算2+8",grant)
        s = self.work()
        self.bridge.dispatch.assert_not_called()
        self.assertEqual(s["tickets"][0]["stage"],"approval")
        self.engine.command("decision",dict(request_id=uuid4().hex,id=1,choice="plan_session",
                    review=s["conversation"][-1]["replies"][0]["event"]))
        def do_work(*args):
            route = self.bridge.dispatch.call_args.kwargs["route"]
            self.assertNotIn(self.secret,str(route))
            frame = base64.b64encode(b"\xff\xd8fake\xff\xd9").decode()
            data = dict(messages=[dict(role="user",content=[
                dict(type="image_url",image_url=dict(url="data:image/jpeg;base64,"+frame))])],max_tokens=45)
            for field in ("action","complete"):
                shape = dict(type="object",properties={field:dict(type="string")})
                data["response_format"] = dict(type="json_schema",json_schema=dict(schema=shape))
                req = Request(route["llm"]+"/v1/chat/completions",data=json.dumps(data).encode(),
                              headers={"Authorization":"Bearer "+route["token"]})
                with urlopen(req,timeout=2) as res:
                    self.assertEqual(res.status,200)
                if field=="action":
                    self.engine.progress(dict(id=self.bridge.dispatch.call_args.args[0],app="Calculator",
                                             frame=2,progress="keys",outcome="ok"))
            return dict(ok=True,body="10",verified="planner",
                        receipt=dict(tool="use_calculator",turns=1,frames=2,number="10"))
        self.bridge.receive.side_effect = do_work
        state = self.work()
        usage = state["operations"]["usage"][1]
        self.assertEqual((usage["images"],usage["visualPlans"],usage["visualChecks"]),(2,1,1))
        self.assertLessEqual(usage["firstActionMs"],usage["elapsedMs"])
        self.assertGreater(usage["desktopMs"],0)
        self.assertEqual(state["tickets"][0]["result"],"10")
        self.assertEqual(self.post.call_count,4)
        self.chat("上一次的结果是多少",grant)
        self.engine.command("decision",dict(request_id=uuid4().hex,id=0,choice="end_operations",
                            review=state["operations"]["grant"]))
        with self.assertRaisesRegex(ValueError,"桌面授权"):
            self.work()
        self.assertEqual(self.post.call_count,4)


class TransportTests(unittest.TestCase):
    @patch("relay.model_gateway.http.client.HTTPSConnection")
    def test_do_not_follow_redirects_or_display_server_errors(self,connect):
        res = connect.return_value.getresponse.return_value
        res.status = 302
        with self.assertRaisesRegex(ValueError,"302"):
            gw.post(gw.PROVIDERS["deepseek"],uuid4().hex,b"{}")
        connect.assert_called_once_with("api.deepseek.com",timeout=32)
        res.read.assert_not_called()
        connect.return_value.close.assert_called_once()

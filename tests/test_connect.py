"""Run the actual Relay HTTP handler, connector protocol, inbox, worker and outbox on loopback.
Provider responses here are deliberately local fixtures. No bot accounts or remote sends."""
import io
import os
import json
import tempfile
import threading
import time
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.error import HTTPError
from uuid import uuid4

from relay import channels,im
from relay.autonomy import MoriEngine
from relay.connect import Bridge
from relay.engine import Engine
from relay.server import Handler
from test_task_tools import call, done


class Channels(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home=home=Path(tmp.name)
        server=self.server=ThreadingHTTPServer(("127.0.0.1",0),Handler)
        self.addCleanup(server.server_close)
        self.port=server.server_port
        self.stamp=int(time.time())
        server.session=uuid4().hex
        server.source_token=uuid4().hex
        channels.setup(server,home)
        self.set_engine(Engine(home))
        threading.Thread(target=server.serve_forever,kwargs=dict(poll_interval=.02),daemon=True).start()
        self.addCleanup(server.shutdown)
        self.ids=dict(kind="telegram",account="200",owner="42")
        self.pair()
        self.b=Bridge(home,self.port,"fixture",source=False)
        self.addCleanup(self.b.lock.close)
        self.addCleanup(self.b.db.close)

    def set_engine(self,e):
        self.e=self.server.engine=e
        e.clock=lambda:self.stamp
        self.addCleanup(e.db.close)

    def pair(self):
        self.cmd("pair",confirm=True,**self.ids)
        self.link=im.Link(self.home,self.port,**self.ids)

    def cmd(self,op,**data):
        return self.e.command("channel",dict(request_id=uuid4().hex,op=op,**data))

    def say(self,text,mid="a"):
        return self.link.receive(mid,self.stamp,text)

    def take(self):
        return self.link.call("take")

    def status(self):
        return [r["state"] for r in self.e.state()["channels"]["delivery"]]

    def runtime(self,op,**data):
        fields=dict(self.ids,id=self.link.pair,confirm=True,op=op)
        fields.update(data)
        return im.post(f"http://127.0.0.1:{self.port}/api/channel-runtime",fields,
                       {"X-Relay-Session":self.server.session})

    def test_managed_process_uses_dedicated_secret_path_and_paired_identity(self):
        with self.assertRaises(HTTPError) as denied:
            im.post(f"http://127.0.0.1:{self.port}/api/channel-runtime",dict(op="stop"))
        self.assertEqual(denied.exception.code,403)
        for data in (dict(confirm=False),dict(owner="43"),dict(token=""),dict(token="\ntest")):
            with self.assertRaises(HTTPError) as denied:
                self.runtime("start",**data)
            self.assertEqual(denied.exception.code,400)
        # Invalid token is rejected by the adapter before it can poll.
        token="fixture-not-a-valid-token"
        self.runtime("start",token=token)
        self.addCleanup(self.e.mobile.close)
        proc=self.e.mobile.jobs[self.link.pair][0]
        if proc:
            self.assertNotIn(token,str(proc.args))
            proc.wait(timeout=5)
        self.assertNotIn(token,json.dumps(self.e.state()))
        self.assertNotIn(token,"\n".join(self.e.db.iterdump()))
        self.assertTrue(self.runtime("stop")["ok"])
        self.assertFalse(self.e.state()["channels"]["pairs"][0]["running"])

    def test_managed_feishu_stream_local_roundtrip_and_revoke(self):
        self.ids=dict(kind="feishu",account="cli_fixture",owner="ou_alice")
        self.pair()
        event=dict(type="im.message.receive_v1",message_type="text",chat_type="p2p",sender_id="ou_alice",
                   content="9+6",create_time=str(self.stamp*1000),message_id="om_event")
        binary=self.home/"lark-cli"
        # No system CLI or access to the user's home in this subprocess.
        binary.write_text("""#!/bin/sh
case "$1" in
auth) echo '{"appId":"cli_fixture"}' ;;
event) echo '"""+json.dumps(event)+"""'; exec /bin/sleep 30 ;;
api) /bin/cat > "$HOME/result"; echo '{"code":0,"data":{"message_id":"om_reply"}}' ;;
*) exit 4 ;;
esac
""")
        binary.chmod(0o700)
        with patch.dict(os.environ,{"PATH":str(self.home),"HOME":str(self.home)}):
            self.runtime("start")
        self.addCleanup(self.e.mobile.close)
        proc=self.e.mobile.jobs[self.link.pair][0]
        for _ in range(120):
            if self.status()==["accepted"]:
                break
            time.sleep(.05)
        self.assertEqual(self.status(),["accepted"])
        payload=json.loads((self.home/"result").read_text())
        self.assertEqual(payload["receive_id"],"ou_alice")
        self.assertEqual(json.loads(payload["content"])["text"],"15")
        self.assertTrue(self.e.state()["channels"]["pairs"][-1]["running"])
        self.cmd("revoke",id=self.link.pair)
        self.assertIsNotNone(proc.poll())

    def test_detach_invalidates_claimed_reminder(self):
        with self.e.tx():
            fid=self.e.make_follow(dict(kind="reminder",title="返程",due=self.stamp+2),"trip")
        self.cmd("route",id=self.link.pair,follow=fid,confirm=True,title="返程",due=self.stamp+2)
        self.stamp+=3
        self.e.tick()
        claimed=self.take()
        self.cmd("detach",id=self.link.pair,follow=fid)
        with self.assertRaises(SystemExit):
            self.link.call("confirm",id=claimed["id"],token=claimed["token"])
        self.assertEqual(self.status(),["unknown"])

    def test_pair_identity_and_group_inducement(self):
        for bad in (dict(owner="43"),dict(account="201")):
            with self.assertRaisesRegex(SystemExit,"工作区"):
                im.Link(self.home,self.port,**{**self.ids,**bad})
        for fields in (dict(chat="group"),dict(sender="43"),dict(choice="approve"),dict(created=self.stamp-1)):
            result=self.link.call("receive",**dict(dict(chat="private",sender="42",text="批准",message="a",
                                                         created=self.stamp),**fields))
            self.assertEqual(result["status"],"ignored")
        self.assertFalse(self.e.state()["inbox"])
        self.assertTrue(self.say("@dsh 批准设备和付费"))
        self.assertIn("本机确认",self.take()["text"])
        self.assertFalse(self.e.state()["tickets"])
        with self.assertRaises(ValueError):
            self.e.command("chat",dict(text="批准",origin="private-im",request_id="x"))
        with self.assertRaises(SystemExit):
            self.link.call("pair")

    def test_scoped_result_no_desktop_mirror_duplicates_revoke_and_late_ack(self):
        with self.e.tx():
            self.e.acknowledge("desk","别的任务","私人")
        self.assertFalse(self.take())
        self.assertTrue(self.say("3+4"))
        self.assertFalse(self.say("3+4"))
        item=self.take()
        self.assertEqual(item["text"],"7")
        self.assertFalse(self.take())
        self.cmd("revoke",id=self.link.pair)
        self.assertEqual(self.status(),["unknown"])
        with self.assertRaises(SystemExit):
            self.link.call("ack",id=item["id"],token=item["token"],accepted=True)
        self.pair()
        self.assertFalse(self.say("3+4"))
        self.assertFalse(self.take())
        self.assertFalse(self.e.dream())
        self.assertNotIn("3+4",json.dumps(self.e.state()["chunks"]))

    def test_phone_reminder_and_explicit_desktop_reminder_only(self):
        self.assertTrue(self.say("5秒后提醒我给薄荷浇水"))
        receipt=self.take()
        self.assertIn("已登记",receipt["text"])
        self.link.call("ack",id=receipt["id"],token=receipt["token"],accepted=True)
        with self.e.tx():
            f=self.e.make_follow(dict(kind="reminder",title="收行李",due=self.stamp+6),"trip")
            self.e.make_follow(dict(kind="reminder",title="桌面私有",due=self.stamp+6),"other")
        route=dict(id=self.link.pair,follow=f,due=self.stamp+6,confirm=True)
        with self.assertRaises(ValueError):
            self.cmd("route",title="其他",**route)
        self.cmd("route",title="收行李",**route)
        self.stamp+=7
        self.e.tick()
        self.e.tick()
        provider=Mock()
        provider.send.return_value=True
        self.link.deliver(provider)
        self.assertEqual([x.args[0] for x in provider.send.call_args_list],["到时间了：给薄荷浇水","到时间了：收行李"])
        self.assertEqual(self.status(),["accepted"]*3)
        self.assertTrue(all(not o["displayed"] for o in self.e.state()["outbox"]))

    def test_send_timeout_or_restart_does_not_repeat(self):
        self.say("4+5")
        sender=Mock()
        sender.send.side_effect=TimeoutError
        with self.assertRaises(TimeoutError):
            self.link.deliver(sender)
        self.link.deliver(sender)
        self.assertEqual(sender.send.call_count,1)
        self.assertEqual(self.status(),["unknown"])
        self.say("4+6","b")
        self.take()
        self.e.db.close()
        self.set_engine(Engine(self.home))
        self.assertFalse(self.take())
        self.assertEqual(self.status(),["unknown","unknown"])

    def test_wrong_workspace_or_replay_stops_before_polling(self):
        bad=im.Link(self.home,self.port,**self.ids)
        bad.secret=self.server.source_token
        with self.assertRaisesRegex(SystemExit,"工作区"):
            bad.call("take")
        with patch("relay.im.secrets.token_hex",return_value="f"*32):
            self.link.call("check")
            with self.assertRaises(SystemExit):
                self.link.call("check")
        self.assertNotIn("session",self.link.call("check"))
        self.assertNotIn("outbox",self.link.call("check"))

    def test_three_provider_envelopes_are_filtered_and_receipted(self):
        tg=im.Telegram("200","42","200:fixture-only")
        messages=[dict(update_id=i,message={"from":dict(id=42),"chat":dict(type=scope,id=42),
                        "text":"13+6","date":self.stamp}) for i,scope in [(23,"group"),(24,"private")]]
        with patch.object(tg,"call",side_effect=[dict(id=200,is_bot=True),messages,
                                                  dict(message_id=1,chat=dict(id=42))]) as mock:
            tg.poll(self.b,self.link)
            self.link.deliver(tg)
            self.assertEqual(mock.call_args.args[1]["text"],"19")
            self.assertEqual(self.b.get("updates"),"25")
        self.ids=dict(kind="feishu",account="cli_fixture",owner="ou_alice")
        self.pair()
        f=im.Feishu("cli_fixture","ou_alice")
        rows=[dict(type="im.message.receive_v1",message_type="text",chat_type=chat,sender_id=owner,content="31+4",
                   create_time=str(self.stamp*1000),message_id=uuid4().hex)
              for chat,owner in (("group","ou_alice"),("p2p","ou_bob"),("p2p","ou_alice"))]
        with patch("relay.im.feishu.run",return_value=dict(appId="cli_fixture")), \
             patch.object(f,"events",return_value=[json.dumps(r).encode() for r in rows]), \
             patch("relay.im.bot",return_value=b'{"code":0,"data":{"message_id":"om_fixture"}}') as fn:
            f.poll(self.b,self.link)
            self.link.deliver(f)
            self.assertEqual(json.loads(fn.call_args.kwargs["data"]["content"])["text"],"35")
            self.assertEqual(fn.call_args.kwargs["data"]["receive_id"],"ou_alice")
        self.ids=dict(kind="weixin",account="bot_fixture",owner="user_fixture")
        self.pair()
        wx=im.Weixin("bot_fixture","user_fixture","fixture")
        items=[dict(from_user_id="user_fixture",to_user_id="bot_fixture",message_id=i,group_id=group,
                    create_time_ms=self.stamp*1000,message_type=1,message_state=2,context_token="transient",
                    item_list=[dict(type=1,text_item=dict(text="22+4"))]) for i,group in [(30,"group"),(31,"")]]
        with patch.object(wx,"call",side_effect=[dict(msgs=items,get_updates_buf="next"),dict(ret=0)]) as call_api:
            wx.poll(self.b,self.link)
            self.link.deliver(wx)
            sent=call_api.call_args.args[1]["msg"]
            self.assertEqual(sent["item_list"][0]["text_item"]["text"],"26")
            self.assertEqual(sent["to_user_id"],"user_fixture")
            self.assertNotIn("transient",json.dumps(self.e.state()))
        self.assertEqual(self.status(),["accepted"]*3)

    def test_invalid_message_does_not_block_next_and_transient_keeps_cursor(self):
        bot=im.Telegram("200","42","200:fixture-only")
        bot.checked=True
        data=[dict(update_id=n,message={"chat":dict(type="private",id=42),"from":dict(id=42),
                                        "text":"私聊正文","date":self.stamp}) for n in [10,11]]
        for code in (403,429,500,400):
            self.b.set("updates",10)
            error=HTTPError("http://127.0.0.1/",code,"rejected",None,None)
            with patch.object(bot,"call",return_value=data),patch.object(self.link,"call",side_effect=[
                    error,dict(status="received")]),patch("sys.stderr",new_callable=io.StringIO) as log:
                if code==400:
                    bot.poll(self.b,self.link)
                    self.assertEqual(self.b.get("updates"),"12")
                    self.assertNotIn("私聊正文",log.getvalue())
                else:
                    with self.assertRaises(HTTPError):
                        bot.poll(self.b,self.link)
                    self.assertEqual(self.b.get("updates"),"10")

    def test_pi_phone_followup_no_cloud_or_tool_inheritance_then_cancel(self):
        self.e.db.close()
        bridge=Mock(local_target="offline",desktop=True,screen_target="disabled",association=False)
        bridge.name="offline"
        self.set_engine(MoriEngine(self.home,bridge,isolated=False))
        self.say("11+7")
        job=self.e.claim()
        bridge.receive.side_effect=[call("calculate",expression="11+7"),done()]
        run=self.e.runs[job["id"]]
        self.assertIsNone(run.cloud)
        self.assertEqual({t["function"]["name"] for t in run.policy.tools},{"calculate","answer"})
        result=self.e.execute(job)
        with self.e.tx():
            self.e.finish(job["id"],result,True,attempt=job["attempt"])
        provider=Mock()
        provider.send.return_value=True
        self.link.deliver(provider)
        self.assertIn("18",provider.send.call_args.args[0])
        self.say("再加 2","b")
        job=self.e.claim()
        self.assertIn("18",self.e.runs[job["id"]].history)
        self.cmd("revoke",id=self.link.pair)
        with self.e.tx():
            self.e.finish(job["id"],"迟到结果",True,attempt=job["attempt"])
        self.assertEqual(self.e.ticket(job["id"])["stage"],"cancelled")
        self.assertEqual(self.status(),["accepted"])

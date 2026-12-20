import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from relay import clocks,feishu,forecast_mcp,mcp,suggestions,toolbox,watch
from relay.autonomy import MoriEngine
from relay.text_bridge import TextBridge


def at(hour,minute=0,day=25):
    return int(datetime(2026,12,day,hour,minute).timestamp())


class MonitoringTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home=Path(tmp.name)
        self.now=at(18)
        self.open()
        self.account=patch("relay.feishu.account",return_value=("one","fixture")).start()
        patch("relay.feishu.run",side_effect=AssertionError("no live accounts")).start()
        self.addCleanup(patch.stopall)

    def open(self):
        self.e=MoriEngine(self.home,TextBridge(model="offline"),isolated=False)
        self.e.clock=lambda:self.now
        self.e.client.page="me"
        self.addCleanup(self.e.db.close)

    def cmd(self,action,**data):
        return self.e.command(action,dict(request_id=uuid4().hex,**data))

    def chat(self,body,**data):
        return self.cmd("chat",mori=True,text=body,**data)

    def changes(self):
        return self.e.rows("""SELECT o.* FROM outbox o JOIN inbox i ON o.event=i.id
                             WHERE i.kind IN ('watch.hit','calendar.change') ORDER BY o.id""")

    def bind(self):
        self.chat("记住：坐火车提前一小时提醒我")
        self.events=[dict(uid="a",title="青岛列车",start=at(8,20,26),end=at(10,40,26)),
                     dict(uid="b",title="预约接送",start=at(7,15,26),end=at(7,28,26))]
        with patch("relay.feishu.agenda",return_value=self.events):
            self.e.app_request(dict(app="calendar",op="connect",identity="one",observe=True,hours=24))
        event=self.e.occurrences()[0]
        rule=list(self.e.reminder_rules())[0]
        due=event["start"]-3600
        self.chat("留意发车改期",follow=dict(kind="reminder",title="车站",due=due,calendar=dict(
                   due=due,minutes=60,rule=rule["version"],version=event["version"])))
        return self.e.calendar_changes()[0]["follow"]

    def shift(self,minute=40):
        self.events[0]["start"]=at(7,minute,26)
        with patch("relay.feishu.agenda",return_value=self.events):
            self.e.app_request(dict(app="calendar",op="refresh"))
        return self.e.calendar_changes()[0]

    def apply(self,x,op):
        return self.cmd("attention",op=op,signature=x.get("signature"),follow=x["follow"],revision=x["revision"])

    def test_trip_impact_and_separate_takeover(self):
        fid=self.bind()
        x=self.shift()
        y=self.shift()
        self.assertEqual(x,y)
        self.assertEqual(len(self.changes()),1)
        self.assertEqual(x["target"],at(6,40,26))
        self.assertIn("一小时",x["preference"])
        for phrase in ("07:15","07:20","06:40","40 分钟","接送"):
            self.assertIn(phrase,self.changes()[0]["body"])
        self.chat("接送我自己处理")
        new=self.e.calendar_changes()[0]
        self.assertFalse(new["related"])
        self.assertRaises(ValueError,self.apply,x,"adjust")
        self.apply(new,"adjust")
        self.assertEqual(self.e.one("SELECT due FROM follows WHERE id=?",fid)["due"],at(6,40,26))
        self.assertEqual(self.events[1]["start"],at(7,15,26))
        self.apply(self.e.calendar_changes()[0],"undo")
        self.assertEqual(self.e.one("SELECT due FROM follows WHERE id=?",fid)["due"],at(7,20,26))

    def test_before_digest_default_quiet_expiry_and_strong_alarm(self):
        fid=self.bind()
        self.now=at(23)
        first=self.shift()
        self.assertEqual(self.changes()[0]["exit"],"digest")
        self.assertTrue(first["pending"])
        self.assertEqual(first["deadline"],at(6,40,26))
        self.now=at(6,40,26)
        self.e.tick()
        self.assertRaises(ValueError,self.apply,first,"adjust")
        self.assertFalse(self.e.personal_state()["monitor"]["decisions"])
        self.assertEqual(self.changes()[0]["exit"],"silent")
        self.now=at(8,2,26)
        self.e.q("UPDATE follows SET due=? WHERE kind='digest'",at(8,0,26))
        self.e.tick()
        self.e.tick()
        self.assertFalse(self.e.one("SELECT * FROM outbox WHERE digest IS NOT NULL AND id=?",first["notice"]))
        self.assertEqual(self.e.one("SELECT count(*) n FROM inbox WHERE kind='timer.fire' AND follow=?",fid)["n"],1)

    def test_only_explicit_urgent_override(self):
        self.cmd("settings",urgent_calendar=True)
        self.bind()
        self.now=at(23)
        for _ in range(10):
            self.shift()
        self.assertEqual([x["exit"] for x in self.changes()],["send"])
        self.assertEqual(self.e.personal_state()["monitor"]["decisions"][0]["exception"],1)
        for m in (32,40,32):
            self.shift(m)
        self.assertEqual(len(self.changes()),4)
        self.assertEqual(self.changes()[-1]["exit"],"digest")  # rate limit still binds

    def group(self):
        self.e.app_request(dict(app="im",op="connect",identity="one",hours=24))
        self.chat("关注搬家",follow=dict(kind="watch",title="搬家",app="im",due=self.now+36000))
        return self.e.one("SELECT id FROM follows WHERE kind='watch'")["id"]

    def test_paginated_25_events_and_missing_window(self):
        fid=self.group()
        self.now+=301
        rows=[dict(time=self.now-i,token=f"x{i}",title=f"搬家改到 {i} 号") for i in range(25)]
        pages=[feishu.SearchPage(rows[i:i+8],cursor=str(i+8) if i<24 else None) for i in range(0,25,8)]
        with patch("relay.feishu.search",side_effect=pages) as query:
            self.e.sync_apps()
        self.assertEqual(len(self.changes()),25)
        self.assertEqual(query.call_count,4)
        self.assertEqual(query.call_args.kwargs["cursor"],"24")
        span=watch.coverage(self.e,{"id":fid})
        self.assertEqual(span["count"],25)
        self.assertFalse(span["gap"])
        self.now+=301
        with patch("relay.feishu.search",return_value=feishu.SearchPage(rows,cursor="loop")):
            self.e.sync_apps()
        broken=watch.coverage(self.e,{"id":fid})
        self.assertEqual(broken["gap"],span["covered_to"])
        self.assertTrue(broken["problem"])
        self.assertEqual(len(self.changes()),25)
        self.now+=301
        with patch("relay.feishu.search",side_effect=pages):
            self.e.sync_apps()
        self.assertFalse(watch.coverage(self.e,{"id":fid})["gap"])
        self.assertEqual(len(self.changes()),25)

    def test_recovered_group_digest_requires_same_current_version_and_delivers_once(self):
        self.now=at(23)
        fid=self.group()
        row=dict(time=self.now+1,token="a",title="搬家日期待确认")
        def sync(rows):
            self.now+=301
            with patch("relay.feishu.search",return_value=rows):
                self.e.sync_apps()
        sync([row])
        first=self.changes()[-1]
        self.assertEqual(first["exit"],"digest")
        sync(feishu.SearchPage([],incomplete=True))
        self.assertEqual(self.changes()[-1]["exit"],"silent")
        sync([])
        self.assertEqual(self.changes()[-1]["exit"],"silent")
        self.assertEqual(self.e.one("SELECT follow FROM missed_checks")["follow"],fid)
        sync([row])
        self.assertEqual(self.changes()[-1]["exit"],"digest")
        self.assertEqual(self.changes()[-1]["id"],first["id"])
        self.now=at(7,55,26)
        sync([row])
        with self.e.tx():
            self.e.q("UPDATE follows SET due=? WHERE kind='digest'",self.now)
        self.e.tick()
        self.assertIsNotNone(self.changes()[-1]["published"])
        sync(feishu.SearchPage([],incomplete=True))
        sync([row])
        self.assertEqual(len(self.changes()),1)

    def test_natural_weekly_watch_is_a_proposal_even_with_no_source(self):
        for phrase,expected in (("这周帮我留意阳台夜间低温，只有可能影响薄荷时才说",at(23,59,27)+59),
                               ("未来一周，帮我留意小区供暖",self.now+7*86400)):
            draft=self.chat(phrase)
            self.assertEqual(draft["watch"]["due"],expected)
        self.assertFalse(self.e.rows("SELECT * FROM follows WHERE kind='watch'"))
        self.assertFalse(self.e.claim())

    def test_remote_edit_same_id_duplicates_late_retract_then_account_change(self):
        fid=self.group()
        def feed(title,late=False,withdrawn=False):
            self.now+=301
            row=dict(time=self.now-(900 if late else 0),token="one",title=title,withdrawn=withdrawn)
            with patch("relay.feishu.search",return_value=[row]):
                self.e.sync_apps()
        for label in ("搬家确认","搬家延期","搬家延期","搬家确认","搬家延期"):
            feed(label)
        self.assertEqual(len(self.changes()),4)
        feed("更早记录",late=True)
        self.assertEqual(len(self.changes()),4)
        feed("不再展示",withdrawn=True)
        self.assertIsNone(self.e.one("SELECT * FROM watch_facts"))
        self.account.return_value=("two","other")
        self.now+=301
        with patch("relay.feishu.search") as search:
            self.e.sync_apps()
            self.e.sync_apps()
            search.assert_not_called()
        span=watch.coverage(self.e,{"id":fid})
        self.assertEqual(span["failures"],1)
        self.assertEqual(span["next_check"]-self.now,60)
        self.assertIsNotNone(span["gap"])

    def test_mint_threshold_transition_and_revocation_real_stdio(self):
        file=self.home/"forecast.csv"
        conf=mcp.pin(mcp.spec(script=forecast_mcp.__file__,args=[str(file)]),"night_forecast")
        with self.e.tx():
            toolbox.connect(self.e,"mcp",conf)
        cfg=toolbox.connection(self.e,"mcp")
        rule=dict(via=cfg["revision"],place="院子",threshold=8,every=300,confirm=True)
        self.chat("夜间低温留意薄荷",follow=dict(title="阳台薄荷",kind="watch",due=self.now+22000,weather=rule))
        for low in [10,8,7,7,6,9,5]:
            file.write_text(f"place,date,low_c\n院子,2026-12-25,{low}\n")
            self.now+=301
            self.e.sync_apps()
        self.assertEqual(len(self.changes()),2)
        self.assertIn("5°C",self.changes()[-1]["body"])
        self.assertFalse(self.e.runs)
        self.cmd("tools",kind="mcp",op="disconnect",revision=cfg["revision"])
        self.now+=301
        with patch("relay.mcp.read") as fetch:
            self.e.sync_apps()
            fetch.assert_not_called()
        self.assertEqual(self.e.one("SELECT status FROM follows WHERE kind='watch'")["status"],"paused")

    def test_weather_health_is_local_and_missing_interval_survives_recovery(self):
        file=self.home/"nights.csv"
        conf=mcp.pin(mcp.spec(script=forecast_mcp.__file__,args=[str(file)]),"night_forecast")
        with self.e.tx():
            toolbox.connect(self.e,"mcp",conf)
        cfg=toolbox.connection(self.e,"mcp")
        rule=dict(via=cfg["revision"],place="东院",threshold=7,every=300,confirm=True)
        follow=dict(title="窗台幼苗",kind="watch",due=self.now+18000,weather=rule)
        self.cmd("tools",kind="switch",name="mcp_read",enabled=False)
        with self.assertRaisesRegex(ValueError,"暂停"):
            self.chat("查看低温",follow=follow)
        self.cmd("tools",kind="switch",name="mcp_read",enabled=True)
        self.chat("留意窗台幼苗，东院今晚低于 7°C 时提醒我。",follow=follow)
        def ask(q):
            self.chat(q)
            self.assertIsNone(self.e.claim())
            return self.e.one("SELECT body FROM outbox ORDER BY id DESC LIMIT 1")["body"]
        self.assertIn("尚未检查",ask("你替我在看什么？"))
        file.write_text("place,date,low_c\n东院,2026-12-25,6\n")
        self.e.sync_apps()
        self.assertIn("6°C",ask("上次什么时候查的？"))
        file.write_text("place,date,low_c\n东院,2026-12-25,5\n")
        self.now+=301
        self.e.sync_apps()
        self.assertIn("5°C",ask("你在看什么？"))
        self.assertEqual(len(self.changes()),1)
        file.write_text("place,date,low_c\n东院,2026-12-24,5\n")
        self.now+=301
        self.e.sync_apps()
        report=ask("上次什么时候查的？")
        self.assertIn("暂时无法判断",report)
        self.assertNotIn("5°C",report)
        self.now+=63
        file.write_text("place,date,low_c\n东院,2026-12-25,11\n")
        self.e.sync_apps()
        result=ask("你替我在看什么？")
        for s in ("漏查","11°C","下次计划"):
            self.assertIn(s,result)
        self.assertFalse(self.e.personal_state()["monitor"]["decisions"])
        self.assertEqual(len(self.e.personal_state()["monitor"]["missed"]),1)

    def test_stale_weather_not_published_in_digest_and_recovery_uses_latest_reading(self):
        file=self.home/"nights.csv"
        cfg=mcp.pin(mcp.spec(script=forecast_mcp.__file__,args=[str(file)]),"night_forecast")
        with self.e.tx():
            toolbox.connect(self.e,"mcp",cfg)
        self.cmd("settings",limit=0)
        rule=dict(via=toolbox.connection(self.e,"mcp")["revision"],place="阳台",threshold=8,every=300,confirm=True)
        self.chat("关注薄荷",follow=dict(title="薄荷",kind="watch",due=self.now+5400,weather=rule))
        for temp in (6,4):
            self.now+=310
            file.write_text(f"place,date,low_c\n阳台,2026-12-25,{temp}\n")
            self.e.sync_apps()
        self.assertEqual(len(self.changes()),1)
        self.assertIn("4°C",self.changes()[0]["body"])
        def digest():
            with self.e.tx():
                self.e.q("UPDATE follows SET due=? WHERE kind='digest'",self.now)
            self.e.tick()
        self.now+=701
        digest()
        self.assertIsNone(self.changes()[0]["published"])
        self.now+=30
        self.e.sync_apps()
        digest()
        self.assertEqual(self.changes()[0]["published"],self.now)
        self.assertEqual(len(self.changes()),1)

    def test_named_takeover_does_not_stop_other_commitments(self):
        for name in ("接送","车次"):
            self.chat("关注"+name,follow=dict(title=name,kind="watch",due=self.now+18000))
        self.chat("接送我自己处理")
        self.assertEqual([x["title"] for x in self.e.rows(
             "SELECT title FROM follows WHERE kind='watch' AND status='active'")],["车次"])

    def test_missing_timezone_does_not_block_delivery_or_replay_after_restart(self):
        from relay import admin
        tz=clocks.zone("America/New_York")
        sat=int(datetime(2026,12,26,1,30,tzinfo=tz).timestamp())
        mon=clocks.weekday_start(sat,"America/New_York")
        self.assertEqual(datetime.fromtimestamp(mon,tz).strftime("%d %H:%M"),"28 01:30")
        self.chat("周期",follow=dict(title="喝水",due=self.now+60,kind="reminder",cadence="daily",timezone="Asia/Shanghai"))
        self.chat("一次",follow=dict(title="拍照",due=self.now+63,kind="reminder"))
        self.now+=70
        def fired():
            return [r["body"] for r in self.e.rows("SELECT body FROM inbox WHERE kind='timer.fire' AND body IN ('喝水','拍照') ORDER BY id")]
        with patch("relay.clocks.ZoneInfo",side_effect=clocks.ZoneInfoNotFoundError("missing")):
            self.assertFalse(admin.diagnosis(self.home,self.home)["timeZones"])
            with self.assertRaisesRegex(ValueError,"tzdata"):
                clocks.zone("Asia/Shanghai")
            self.e.tick()
            self.e.tick()
            self.assertIn("tzdata",self.e.one("SELECT problem FROM timer_issues")["problem"])
            self.assertEqual(fired(),["喝水","拍照"])
        self.e.db.close()
        self.open()
        self.now+=601
        self.e.tick()
        self.assertFalse(self.e.one("SELECT 1 FROM timer_issues"))
        self.assertEqual(fired(),["喝水","拍照"])
        self.now+=86400
        self.e.tick()
        self.assertEqual(fired(),["喝水","拍照","喝水"])

    def test_dst_transition_clock_and_missed_windows(self):
        tz=clocks.zone("America/New_York")
        stamp=lambda m,d,h:int(datetime(2026,m,d,h,30,tzinfo=tz).timestamp())
        anchor=stamp(3,7,2)
        clock=dict(timezone="America/New_York",local_clock="02:30:00",weekday=5)
        gap=clocks.following_time(anchor,anchor,"daily",clock)
        self.assertEqual(datetime.fromtimestamp(gap,tz).strftime("%H:%M"),"03:00")
        self.assertEqual(clocks.following_time(gap,gap,"daily",clock),stamp(3,9,2))
        clock["local_clock"]="01:30:00"
        fold=clocks.following_time(stamp(10,31,1),stamp(10,31,1),"daily",clock)
        self.assertEqual(clocks.following_time(fold,fold,"daily",clock),stamp(11,2,1))
        self.chat("每日",follow=dict(title="冲茶",due=self.now+3600,kind="reminder",cadence="daily",timezone="Asia/Shanghai"))
        self.now+=3*86400+7100
        self.e.tick()
        self.e.tick()
        self.assertEqual(len(self.e.rows("SELECT * FROM inbox WHERE kind='timer.fire' AND body='冲茶'")),1)
        self.assertEqual(self.e.one("SELECT missed FROM timer_clock")["missed"],3)

    def test_opt_in_dream_suggestions_until_person_confirms(self):
        def say(text,**kw):
            self.chat(text,**kw)
            job=self.e.claim()
            if job:
                with self.e.tx():
                    self.e.finish(job["id"],"问答",True,attempt=job["attempt"])
        say("我平时带相机",reference=0)
        self.cmd("settings",suggest_preferences=True)
        say("我每次都走楼梯",isolated=True)
        for text in ("我通常喜欢喝花茶","她平时喝咖啡","我通常用这个密码","我这次乘地铁","我答应周三回电话"):
            say(text,reference=0)
        self.e.dream()
        items=suggestions.state(self.e)
        self.assertEqual({x["body"] for x in items},{"我通常喜欢喝花茶","我答应周三回电话"})
        self.assertFalse(self.e.rows("SELECT * FROM memory"))
        self.assertFalse(self.e.rows("SELECT * FROM follows WHERE kind='watch'"))
        fact=next(x for x in items if x["kind"]=="preference")
        self.cmd("suggestion",op="always",id=fact["id"],revision=fact["revision"])
        receipt=next(x for x in suggestions.state(self.e) if x["id"]==fact["id"])
        self.assertEqual(self.e.one("SELECT body FROM memory")["body"],fact["body"])
        self.cmd("suggestion",op="undo",id=fact["id"],revision=receipt["revision"])
        self.e.dream()
        self.assertFalse(self.e.rows("SELECT * FROM memory"))
        self.assertEqual(len(suggestions.state(self.e)),1)
        commit=suggestions.state(self.e)[0]
        self.cmd("suggestion",op="watch",id=commit["id"],revision=commit["revision"],
                 follow=dict(kind="watch",title="回电话",due=self.now+3600))
        self.assertEqual(self.e.one("SELECT title FROM follows WHERE kind='watch'")["title"],"回电话")
        self.cmd("settings",suggest_preferences=False)
        self.assertFalse(suggestions.state(self.e))

    def test_one_retraction_cannot_remove_a_different_newer_source(self):
        fid=self.group()
        self.cmd("settings",limit=0)
        def feed(token,title,stamp=None,withdrawn=False):
            self.now+=301
            row=dict(token=token,time=stamp or self.now,title=title,withdrawn=withdrawn)
            with patch("relay.feishu.search",return_value=[row]):
                self.e.sync_apps()
        feed("old","搬家一号安排")
        feed("fresh","搬家二号安排")
        feed("old","已撤回",withdrawn=True)
        self.assertEqual([x["exit"] for x in self.changes()],["silent","digest"])
        feed("fresh","搬家二号安排")
        feed("fresh","过时撤回",self.now-50,withdrawn=True)
        self.assertEqual(self.changes()[-1]["exit"],"digest")
        feed("fresh","已撤回",withdrawn=True)
        self.assertEqual(self.changes()[-1]["exit"],"silent")
        self.assertFalse(self.e.one("SELECT event FROM watch_facts WHERE follow=?",fid))

    def test_fourteen_day_clock_replay_is_not_a_live_soak(self):
        from datetime import timedelta
        start=datetime(2026,12,26,7,30)
        self.now=int(start.timestamp())-300
        for title,cadence in (("每天喝水","daily"),("工作日简报","weekdays"),("每周读书","weekly")):
            self.chat(title,follow=dict(kind="reminder",title=title,cadence=cadence,due=self.now+300))
        for i in range(14):
            if i in (3,9):
                self.e.db.close()
                self.open()
            self.now=int((start+timedelta(days=i)).timestamp())+30
            self.e.tick()
            self.e.tick()
        rows=self.e.rows("""SELECT i.body,count(*) n,count(distinct i.id) unique_events
             FROM inbox i JOIN outbox o ON o.event=i.id WHERE i.kind='timer.fire'
             AND o.published IS NOT NULL AND i.body IN ('每天喝水','工作日简报','每周读书') GROUP BY i.body""")
        self.assertEqual({r["body"]:r["n"] for r in rows},{"每天喝水":14,"工作日简报":10,"每周读书":2})
        self.assertTrue(all(r["n"]==r["unique_events"] for r in rows))

    def test_twenty_timely_and_thirty_quiet_mixed_cases(self):
        root=self.home
        outcomes=[]
        def fresh():
            self.e.db.close()
            self.home=root/str(len(outcomes))
            self.now=at(18)
            self.open()
        def delivered():
            return self.e.rows("""SELECT o.id,o.published FROM outbox o JOIN inbox i ON i.id=o.event
                      JOIN follows f ON f.id=i.follow WHERE i.kind IN ('timer.fire','watch.hit','calendar.change')
                      AND f.kind IN ('reminder','watch') AND o.published IS NOT NULL""")
        def verify(expected,before,why):
            latest=delivered()[before:]
            self.assertEqual(len(latest),int(expected),why)
            if expected:
                self.assertEqual(latest[0]["published"],self.now,why)
            outcomes.append(expected)
        for i in range(10):
            fresh()
            night=i>=6
            if night:
                self.cmd("settings",urgent_calendar=True)
            self.bind()
            self.now=at(23 if night else 18,i)
            self.shift(32+i)
            verify(True,0,"提前改期")
            self.shift(32+i)
            verify(False,1,"同一版本重发")
        for i in range(6):
            fresh()
            self.now=at(22 if i%2 else 18)
            self.chat("约定",follow=dict(title="准时交接",kind="reminder",due=self.now+90,
                                       cadence=["","daily","weekly"][i%3]))
            if i%2:
                self.e.db.close()
                self.open()
            self.now+=90+(86400*3 if i>=4 else 0)
            self.e.tick()
            self.e.tick()
            verify(True,0,"约定提醒或离线后首次可达")
        for i in range(2):
            fresh()
            self.group()
            row=dict(title="搬家变更",time=self.now+10,token=str(i))
            with patch("relay.feishu.search",return_value=[row]):
                self.now+=301
                self.e.sync_apps()
                verify(True,0,"首条群消息")
                self.now+=301
                self.e.sync_apps()
                verify(False,1,"重复群消息")
        for low in (-1,6):
            fresh()
            file=self.home/"local.csv"
            file.write_text(f"place,date,low_c\n院子,2026-12-25,{low}\n")
            conf=mcp.pin(mcp.spec(script=forecast_mcp.__file__,args=[str(file)]),"night_forecast")
            with self.e.tx():
                toolbox.connect(self.e,"mcp",conf)
            rule=dict(via=toolbox.connection(self.e,"mcp")["revision"],place="院子",threshold=8,every=300,confirm=True)
            self.chat("低温",follow=dict(title="薄荷",kind="watch",due=self.now+10000,weather=rule))
            for i in range(2):
                self.now+=301
                self.e.sync_apps()
                verify(i==0,i,"低于授权阈值只提示一次")
        for i in range(16):
            fresh()
            self.bind()
            if i<6:
                self.now=at(22,i)
                self.shift(36+i)
                reason="未授权夜间例外"
            elif i<10:
                self.now=at(6,50,26)
                self.shift(30+i)
                reason="已过最后决定时间"
            elif i<14:
                self.cmd("settings",limit=0)
                self.shift(30+i)
                reason="已达主动上限"
            else:
                self.e.app_request(dict(app="calendar",op="disconnect"))
                self.e.tick()
                reason="来源撤权"
            verify(False,0,reason)
        self.assertEqual((sum(outcomes),len(outcomes)-sum(outcomes)),(20,30))

    def test_twenty_promised_and_thirty_quiet_events(self):
        self.now=at(23)
        for i in range(20):
            self.chat("到点提醒",follow=dict(title=f"交接 {i}",kind="reminder",due=self.now+i+60))
        self.now+=90
        self.e.tick()
        self.e.tick()
        promises=self.e.rows("""SELECT o.* FROM outbox o JOIN inbox i ON o.event=i.id
            WHERE i.kind='timer.fire' AND i.body LIKE '交接 %' AND o.published IS NOT NULL""")
        self.assertEqual(len(promises),20)
        self.assertEqual(len({p["body"] for p in promises}),20)
        with self.e.tx():
            for i in range(30):
                eid=self.e.event("calendar.change",f"普通提议 {i}","test",str(i),thread=f"r-{i}")
                self.e.emit(eid,"alert",f"非紧急变化 {i}",active=True)
        self.assertFalse(self.e.rows("SELECT 1 FROM outbox WHERE body LIKE '非紧急变化 %' AND published IS NOT NULL"))

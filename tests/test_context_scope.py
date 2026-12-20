"""Repeatable synthetic sets. These check scopes and Pi input, not provider accuracy."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from relay import context
from relay.autonomy import MoriEngine
from relay.model_gateway import Gateway
from relay.text_bridge import TextBridge


SUBJECTS = "青岛出行 苏州短途 水彩写生 长途火车 阳台薄荷 海边散步 周末露营 午餐聚会 亲子阅读 雨天通勤 早上跑步 奖学金申请 羽毛球训练 绘本交换 纪念日礼物 咖啡磨豆 晚间冥想 冰箱整理 红茶冲泡 日常录音 培训讲义 游泳装备 摄影背包 图书归还 博物馆预约 卧室灯光 周四课程 徒步补给 登山路线 宠物寄养 晨间浇水 书桌布置 年度体检 西安探亲 帆船体验 自行车维护 长途骑行 海鲜过敏 牙科复诊 装订方式".split()
PAIRS = [
    ("青岛出行","苏州出行","周六几点走？"), ("上海漫展","南京漫展","周六漫展几点？"),
    ("初中同学林阳","小学同学林阳","林阳约了几点？"),("健身房瑜伽","公园瑜伽","瑜伽是什么时间？"),
    ("北京复诊","天津复诊","复诊几点？"),("午餐聚会","晚餐聚会","聚会时间？"),
    ("出租车接送","班车接送","接送几点？"),("酒店入住","公寓入住","入住几点？"),
    ("高铁去杭州","高铁去长沙","周六的高铁几点？"),("办公室直播","家里直播","直播时间？")]


def memory_facts():
    return [(s+"我偏爱方案 "+str(201+i),s+"按哪个方案？") for i,s in enumerate(SUBJECTS)]


def choose(facts):
    return [{k:f[k] for k in ("kind","ref","revision")} for f in facts]


class ScopeTests(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.home=Path(root.name)
        self.open()
        mock=patch("relay.model_gateway.post",side_effect=AssertionError("must stay offline"))
        self.post=mock.start()
        self.addCleanup(mock.stop)

    def open(self):
        self.e=MoriEngine(self.home,TextBridge(model="offline"),gateway=Gateway(),isolated=False)
        self.addCleanup(self.e.db.close)
        self.e.client.page="me"

    def input(self, prompt, **extra):
        g=self.e.gateway.current("me")
        return self.e.command("chat",dict(request_id=uuid4().hex,mori=True,text=prompt,
                    model_version=g.version if g else "local",**extra))

    def take(self, prompt, **extra):
        self.input(prompt,**extra)
        job=self.e.claim()
        self.assertIsNotNone(job,prompt)
        run=self.e.runs[job["id"]]
        content=run.policy.system
        with self.e.tx():
            self.e.finish(job["id"],"离线输入检查",True,attempt=job["attempt"])
        return content

    def cloud(self, records=()):
        g=self.e.gateway.current("me")
        self.e.command("model",dict(provider="deepseek",text=True,source="temporary",key=uuid4().hex,
                           visual=False,version=g.version if g else "local",background=choose(records)))

    def note(self, body, **extra):
        with self.e.tx():
            return self.e.save_note(body,"手动记录",**extra)

    def test_40_retrieval_questions_100_notes_permission_and_subject(self):
        corpus=memory_facts()
        for n,(body,query) in enumerate(corpus):
            self.note(body)
            self.note(("小陈" if n%2 else "同事")+"的"+body.split("我")[0]+"用另一份资料")
        for i in range(20):
            self.note("夏季菜单"+str(i)+"多放薄荷")
        self.assertEqual(self.e.one("SELECT count(*) n FROM memory")["n"],100)
        for cloud in (False,True):
            scores=[]
            for body,query in corpus:
                if cloud:
                    self.cloud([x for x in context.eligible(self.e) if x["body"]==body])
                req=self.take(query,reference=0)
                self.assertNotIn("另一份资料",req)
                self.assertNotIn("多放薄荷",req)
                scores.append(body in req and context.notes(self.e,query)[0]["body"]==body)
            self.assertGreaterEqual(sum(scores),38,[SUBJECTS[i] for i,b in enumerate(scores) if not b])

    def test_near_duplicates_and_positions(self):
        for position in (0,49,99):
            with self.subTest(position=position):
                ids=[]
                for i in range(100):
                    ids.append(self.note("出行带蓝色背包" if i==position else "菜单"+str(i)+"用薄荷"))
                req=self.take("出行带什么背包？",reference=0)
                self.assertIn("蓝色背包",req)
                self.assertNotIn("菜单",req)
                for mid in ids:
                    with self.e.tx():
                        self.e.clear_memory(mid)

    def test_30_unique_and_10_ambiguous_per_provider(self):
        for cloud in (False,True):
            correct=0
            for number,(left,right,query) in enumerate(PAIRS):
                with self.subTest(cloud=cloud,number=number):
                    self.e.db.close()
                    previous=self.home
                    self.home=self.home/(str(int(cloud))+"-"+str(number))
                    self.open()
                    self.home=previous
                    facts=[f"周六{key}，约在{value}" for key,value in
                           [(left,"08:17"),(right,"14:38"),("薄荷浇水","19:43")]]
                    for body in facts:
                        self.take(body,reference=0)
                    if cloud:
                        self.cloud(context.eligible(self.e))
                    choices=self.input(query)
                    self.assertEqual(len(choices.get("choices",[])),2,query)
                    self.assertFalse(self.e.claim())
                    for n,subject in enumerate((left,right,"薄荷浇水")):
                        req=self.take(subject+"几点？")
                        if facts[n] in req:
                            correct+=1
                        for other in facts:
                            if other!=facts[n]:
                                self.assertNotIn(other,req)
            self.assertGreaterEqual(correct,27)

    def test_repeated_question_particles_do_not_outvote_the_subject(self):
        self.take("周六 08:15，东区运动会",reference=0)
        self.take("周六 12:45，西区运动会",reference=0)
        self.assertIn("08:15",self.take("东区运动会在什么时间？"))
        self.assertEqual(len(self.input("运动会在什么时间？")["choices"]),2)
        req=self.take("西区运动会在什么时间？")
        self.assertIn("12:45",req)
        self.assertNotIn("08:15",req)

    def test_no_permission_no_remote_data_even_after_body_was_authorized(self):
        fact="坐火车用枣红背包"
        mid=self.note(fact)
        old=context.eligible(self.e)
        self.cloud(old)
        self.assertIn(fact,self.take("坐火车要用什么背包？"))
        self.note("坐火车用浅蓝背包",mid=mid)
        with self.assertRaises(ValueError):
            self.cloud(old)
        self.cloud()
        self.input("坐火车要用什么背包？")
        self.assertFalse(self.e.claim())
        answer=self.e.one("SELECT body FROM outbox ORDER BY id DESC LIMIT 1")["body"]
        self.assertIn("浅蓝",answer)
        self.assertNotIn("枣红",answer)
        self.post.assert_not_called()

    def test_note_deadline_and_concurrent_edits_apply_to_rules_before_tick(self):
        mid=self.note("坐火车提前一小时提醒我",expires=self.e.now+60)
        note=self.e.state()["memory"][0]
        self.assertEqual(note["expires"],self.e.now+60)
        self.assertEqual(list(self.e.reminder_rules())[0]["minutes"],60)
        self.note("坐火车提前两小时提醒我",mid=mid,expires=note["expires"])
        for action in ("forget","memory"):
            with self.assertRaisesRegex(ValueError,"修改"):
                self.e.command(action,dict(id=mid,revision=note["revision"],body="旧标签页",request_id=uuid4().hex))
        self.e.clock=lambda:note["expires"]
        self.assertFalse(self.e.state()["memory"])
        self.assertFalse(list(self.e.reminder_rules()))
        with self.assertRaisesRegex(ValueError,"到期"):
            self.e.command("memory",dict(id=mid,body="不许复活",request_id=uuid4().hex))
        self.e.tick()
        self.assertFalse(self.e.rows("SELECT id FROM memory WHERE id=?",mid))

    def test_retire_or_expire_fences_reads_and_queued_work(self):
        for mode in ("expiry","edit","forget","learning"):
            with self.subTest(mode=mode):
                self.e.command("settings",dict(learning=True,request_id=uuid4().hex))
                note=self.note("舞会选择深红礼服",expires=self.e.now+60)
                self.cloud([r for r in context.eligible(self.e) if r["ref"]==note and r["kind"]=="note"])
                self.input("舞会选择什么礼服？",reference=0)
                if mode=="expiry":
                    future=self.e.now+61
                    self.e.clock=lambda:future
                if mode=="edit":
                    self.note("改用浅色",mid=note)
                if mode=="forget":
                    self.e.command("forget",dict(id=note,request_id=uuid4().hex))
                if mode=="learning":
                    self.e.command("settings",dict(learning=False,request_id=uuid4().hex))
                job=self.e.claim()
                if job:
                    with self.assertRaises(ValueError):
                        self.e.execute(job)
                    with self.e.tx():
                        self.e.finish(job["id"],"已撤回",False,attempt=job["attempt"])
                self.post.assert_not_called()
                self.assertNotIn("深红",json.dumps(context.notes(self.e,"舞会",True),ensure_ascii=False))

    def test_deep_expiry_between_instructions_and_first_tick(self):
        mid=self.note("上山散步穿棕紫色鞋",expires=self.e.now+45)
        self.take("上山散步穿哪双鞋？",reference=0)
        parent=self.e.runs[1].event
        self.take("延续前面的话题",reference=0)
        middle=self.e.runs[2].event
        self.input("怎么样？",reference=0)
        leaf=self.e.runs[3].event
        with self.e.tx():
            context.refs(self.e,middle,[],[parent],False)
            context.refs(self.e,leaf,[],[middle],False)
        context.validate(self.e,leaf)
        future=self.e.now+46
        self.e.clock=lambda:future
        with self.assertRaises(ValueError):
            context.validate(self.e,leaf)
        self.assertNotIn("棕紫色",self.take("上山散步穿哪双鞋？"))
        self.assertEqual(self.e.ticket(3)["stage"],"cancelled")
        self.assertFalse(self.e.one("SELECT id FROM memory WHERE id=?",mid))
        self.assertIsNotNone(self.e.one("SELECT 1 FROM invalid_context WHERE event=?",leaf))

    def test_connector_revocation_interrupts_descendants_only(self):
        from relay import toolbox
        self.take("飞行课九点",reference=0)
        self.take("出发安排",reference=0)
        self.input("继续详细一点",reference=0)
        self.input("无关问题",reference=0)
        root,child,waiting,other=[self.e.runs[n].event for n in range(1,5)]
        with self.e.tx():
            toolbox.bind(self.e,root,"folder","original")
            context.refs(self.e,child,[],[root],False)
            context.refs(self.e,waiting,[],[child],False)
            toolbox.invalidate(self.e,"folder","other")
            context.validate(self.e,waiting)
            toolbox.invalidate(self.e,"folder","original")
        for eid in (root,child,waiting):
            with self.assertRaises(ValueError):
                context.validate(self.e,eid)
        self.assertEqual(self.e.ticket(3)["stage"],"cancelled")
        context.validate(self.e,other)
        self.assertEqual(self.e.claim()["id"],4)
        self.post.assert_not_called()

    def test_isolation_one_off_and_restart(self):
        mid=self.note("火车提前一小时提醒")
        self.take("这次坐火车提前两小时",reference=0)
        self.assertNotIn("一小时",self.take("火车提前多久？",isolated=True))
        self.assertIn("一小时",self.take("平时火车提前多久？",reference=0))
        self.e.command("forget",dict(id=mid,request_id=uuid4().hex))
        self.e.db.close()
        self.open()
        self.assertNotIn("一小时",self.take("火车提前多久？",reference=0))
        self.assertFalse(context.notes(self.e,"火车",True))
        self.assertFalse(context.notes(self.e,"冰淇淋",True))


if __name__=="__main__":
    unittest.main()

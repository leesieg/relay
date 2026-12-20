import os
import plistlib
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from relay import admin
from relay.engine import Engine
from relay.text_bridge import TextBridge


class InstallationTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory(prefix="Mori 安装 ")
        self.addCleanup(tmp.cleanup)
        self.home=Path(tmp.name).resolve()

    def test_legacy_copy_upgrade_snapshot_no_replay(self):
        with sqlite3.connect(self.home/"relay.sqlite3") as db:
            db.execute("CREATE TABLE memory(id INTEGER PRIMARY KEY, body TEXT, created INTEGER, source TEXT)")
            db.execute("INSERT INTO memory VALUES(41,'慢跑用红鞋',10,'手动记录')")
        e=Engine(self.home)
        self.assertEqual(e.recall("慢跑")[0]["ref"],"note:41")
        with e.tx():
            note=e.save_note("猫咪早餐","手动记录")
            alarm=e.follow("reminder","跑步",e.now+1000)
        self.assertEqual(note,42)
        e.db.close()
        file=self.home/"backup.sqlite3"
        before=admin.snapshot(self.home,file)
        self.assertEqual(file.stat().st_mode&0o077,0)
        self.assertRaises(ValueError,admin.snapshot,self.home,file)
        after=admin.snapshot(file,self.home/"check",restore=True)
        self.assertEqual(before["counts"],after["counts"])
        self.assertRaises(ValueError,Engine,self.home/"check")
        with sqlite3.connect(after["file"]) as db:
            self.assertEqual(db.execute("SELECT title FROM follows WHERE id=?",(alarm,)).fetchone()[0],"跑步")
        with sqlite3.connect(self.home/"relay.sqlite3") as db:
            db.execute("PRAGMA user_version=900")
        self.assertRaises(ValueError,Engine,self.home)

    def test_service_files_include_working_directory_and_no_secrets(self):
        with patch.dict(os.environ,{"DEEPSEEK_API_KEY":"must-never-appear","RELAY_HOME":"/unauthorized-workspace-9753"}):
            for platform in ("darwin","linux"):
                label,path,raw=admin.service_config(self.home,7812,"agent",platform=platform,user=self.home)
                self.assertNotIn(b"must-never-appear",raw)
                self.assertNotIn(b"/unauthorized-workspace-9753",raw)
                self.assertNotIn(b"--open",raw)
                if platform=="darwin":
                    self.assertIn(str(self.home),plistlib.loads(raw)["ProgramArguments"])
                else:
                    self.assertIn(('"'+str(self.home)+'"').encode(),raw)
                self.assertNotEqual(label,admin.service_config(self.home/"x",7812,"agent",platform=platform)[0])
                self.assertFalse(path.exists())

    def test_offline_retry_service_and_exact_removal(self):
        import subprocess
        from types import SimpleNamespace
        home=self.home/'Mori "1" $2 %u'
        for platform in ("darwin","linux"):
            with self.subTest(platform=platform),patch.object(admin.sys,"platform",platform), \
                  patch("relay.admin.Path.home",return_value=self.home),patch("relay.admin.subprocess.run") as run:
                run.side_effect=subprocess.TimeoutExpired("test",1)
                with self.assertRaises(ValueError):
                    admin.service_action("install",home,7100,"basic")
                state=admin.service_action("show",home,7100,"basic")
                path=Path(state["path"])
                self.assertTrue(state["configured"])
                self.assertEqual(path.stat().st_mode&0o077,0)
                run.side_effect=None
                run.return_value=SimpleNamespace(returncode=0)
                self.assertTrue(admin.service_action("install",home,7100,"basic")["installed"])
                self.assertRaises(ValueError,admin.service_action,"install",home,7101,"basic")
                saved=path.read_bytes()
                path.write_bytes(admin.service_config(self.home,7100,"basic")[2])
                self.assertRaises(ValueError,admin.service_action,"remove",home,7100,"basic")
                path.write_bytes(saved)
                if platform=="darwin":
                    run.return_value=SimpleNamespace(returncode=113)
                self.assertFalse(admin.service_action("remove",home,8765,"basic")["installed"])

    def test_service_never_persists_credentials_and_snapshots_do_not_follow_links(self):
        with patch.dict(os.environ,{"RELAY_LOCAL_URL":"http://127.0.0.1:90/v1/chat/completions?token=blocked"}):
            self.assertRaises(ValueError,admin.service_config,self.home,7100,"agent")
        with patch.dict(os.environ,{"RELAY_OLLAMA_MODEL":"https://name@host"}):
            self.assertRaises(ValueError,admin.service_config,self.home,7100,"agent")
        e=Engine(self.home)
        e.db.close()
        dest=self.home/"unexpected"
        link=self.home/"link"
        link.symlink_to(dest)
        self.assertRaises(ValueError,admin.snapshot,self.home,link)
        self.assertFalse(dest.exists())

    def test_only_loopback(self):
        for url in ("https://127.0.0.1:55/v1/chat/completions","http://127.0.0.1:95/x",
                    "http://x@127.0.0.1:95/v1/chat/completions","http://example.com/v1/chat/completions"):
            self.assertRaises(ValueError,TextBridge,url,"qwen")
        self.assertRaises(ValueError,TextBridge,model="z:cloud")
        bridge=TextBridge("http://127.0.0.1:99/v1/chat/completions","qwen")
        with patch("http.client.HTTPConnection.request",side_effect=ConnectionError):
            self.assertRaises(ValueError,bridge.receive,"1",bridge.dispatch("1",lane="text",prompt="hello"))
        self.assertFalse(bridge.jobs)

    def test_cloud_only_no_phantom_desktop_or_model(self):
        with patch.dict(os.environ,{},clear=True):
            engine=admin.startup(self.home,self.home)
            self.addCleanup(engine.db.close)
            engine.client.page="abc"
            self.assertFalse(engine.available("freefall"))
            self.assertFalse(engine.available("local"))
            self.assertRaises(ValueError,engine.list_windows)
            engine.command("chat",dict(mori=True,text="记住：周日散步",request_id=uuid4().hex))
            self.assertRaises(ValueError,engine.command,"chat",dict(mori=True,text="hello",request_id=uuid4().hex))
            engine.command("model",dict(version="local",text=True,visual=False,provider="deepseek",
                                        key=uuid4().hex,source="temporary"))
            engine.command("chat",dict(mori=True,text="hello",request_id=uuid4().hex,
                                       model_version=engine.gateway.current("abc").version))
            run=engine.runs[engine.claim()["id"]]
            self.assertNotIn("use_calculator",str(run.policy.tools))
            self.assertNotIn("edit_document",str(run.policy.tools))
            self.assertRaises(ValueError,engine.command,"chat",dict(mori=True,text="@freefall read",request_id=uuid4().hex))

    def test_no_node_never_fakes_autonomy(self):
        with patch.dict(os.environ,{"PATH":""}):
            self.assertNotEqual(admin.diagnosis(self.home,self.home)["pi"],admin.VERSION)
            self.assertRaises(ValueError,admin.preflight)

    def test_explicit_workspace_only(self):
        a=self.home/"a"
        b=self.home/"b"
        a.mkdir()
        (a/"dsh-api.key").write_text(uuid4().hex)
        (a/"dsh-api.key").chmod(0o600)
        e=admin.startup(b,b)
        self.addCleanup(e.db.close)
        self.assertFalse(e.gateway.describe("x")["saved"])
        self.assertFalse(e.dsh.saved)
        e2=admin.startup(self.home/"c",a)
        self.addCleanup(e2.db.close)
        self.assertTrue(e2.gateway.describe("x")["saved"])
        self.assertFalse(e2.dsh.saved)

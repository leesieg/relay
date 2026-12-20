"""Opt-in smoke test of the install path. No browser, cloud, or personal data."""
import http.client
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from uuid import uuid4
from contextlib import ExitStack
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]


def main():
    if not __debug__:
        raise SystemExit("run with assertions enabled")
    with tempfile.TemporaryDirectory(prefix="Relay 新机 ") as name, ExitStack() as stack:
        root=Path(name)/"stand alone"
        shutil.copytree(ROOT/"relay",root/"relay",ignore=shutil.ignore_patterns("__pycache__","node_modules"))
        env={"HOME":name,"PATH":os.environ["PATH"],"LANG":"en_US.UTF-8","PYTHONUNBUFFERED":"1"}
        def command(*args,**kwargs):
            return subprocess.run(args,cwd=root,env=env,timeout=120,capture_output=True,**kwargs)
        cli=[sys.executable,"-B","-m","relay"]
        if not command(*cli,"--agent","--home",name,"--port","0").returncode:
            raise AssertionError("missing Pi accepted")
        npm=command("npm","ci","--offline","--prefix","relay/pi","--ignore-scripts","--no-fund","--no-audit",
                    "--cache",str(Path.home()/".npm"))
        if npm.returncode:
            raise SystemExit("npm ci --offline unavailable. Populate the package cache first.")
        def close(proc):
            if proc.poll() is None:
                proc.send_signal(signal.SIGINT)
                try:
                    proc.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
            proc.stdout.close()
            proc.stderr.close()
        def api(port,body=None,session=None,status=200):
            with ExitStack() as request:
                conn=http.client.HTTPConnection("127.0.0.1",port,timeout=5)
                request.callback(conn.close)
                headers={"Content-Type":"application/json","X-Calculator-Page":str(uuid4())}
                if body is None:
                    conn.request("GET","/api/state",headers=headers)
                else:
                    headers["X-Relay-Session"]=session
                    conn.request("POST","/api/chat",json.dumps(body),headers)
                response=conn.getresponse()
                assert response.status==status,response.status
                return json.loads(response.read())
        def start(home,mode,*,fresh=True):
            proc=subprocess.Popen([*cli,"--home",str(home),"--port","0",*mode],cwd=root,env=env,
                                  stdout=subprocess.PIPE,stderr=subprocess.PIPE)
            stack.callback(close,proc)
            if b"127.0.0.1" not in proc.stdout.readline():
                raise AssertionError("service launch failed")
            port=int((home/"port").read_text())
            state=api(port)
            assert bool(state.get("operations"))==bool(mode)
            if fresh:
                assert not state["memory"]
            return port,proc
        a,b=Path(name)/"工作 区一",Path(name)/"工作 区二"
        first,_=start(a,[])
        second,proc=start(b,["--agent"])
        assert first!=second
        assert command(*cli,"--home",str(a),"--port","0").returncode
        assert command(*cli,"--home",str(Path(name)/"three"),"--port",str(second)).returncode
        print("standalone · PASS ·",sys.platform,"· locked npm install, two workspaces, port and lock collisions")

        # Exercise durable user decisions across a real process loss and a second restart.
        # This environment has no configured model, credentials, or real app connections.
        old=api(second)["session"]
        api(second,dict(request_id=uuid4().hex,mori=True,text="记住：露营时我会带折叠灯"),old)
        alarm=dict(request_id=uuid4().hex,mori=True,text="3秒后提醒我检查灯泡")
        receipt=api(second,alarm,old)
        state=api(second)
        reminders=[r for r in state["follows"] if r["kind"]=="reminder"]
        assert len(reminders)==1 and not state["tickets"] and not api(first)["memory"]
        due=reminders[0]["due"]
        assert due>time.time()
        proc.kill()
        proc.wait(timeout=8)
        time.sleep(max(0,due-time.time()+.1))
        second,proc=start(b,["--agent"],fresh=False)
        session=api(second)["session"]
        assert session!=old
        api(second,alarm,old,status=403)
        assert api(second,alarm,session)==receipt
        def published(port):
            state=api(port)
            assert any("折叠灯" in r["body"] for r in state["memory"])
            return [r["id"] for r in state["outbox"] if r["purpose"]=="alert" and
                    r["published"] is not None and "检查灯泡" in r["body"]]
        until=time.monotonic()+6
        while not published(second) and time.monotonic()<until:
            time.sleep(.1)
        alerts=published(second)
        assert len(alerts)==1
        close(proc)
        second,_=start(b,["--agent"],fresh=False)
        assert published(second)==alerts
        assert len([r for r in api(second)["follows"] if r["kind"]=="reminder"])==1
        assert not any(r["purpose"]=="alert" for r in api(first)["outbox"])
        print("restart · PASS · persistent memory, revoked page, missed reminder, one delivery")


if __name__=="__main__":
    main()

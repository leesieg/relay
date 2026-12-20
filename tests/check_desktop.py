"""Opt-in desktop end-to-end trial using a disposable database and the formal localhost API."""
import argparse
import http.client
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager,closing
from pathlib import Path
from uuid import uuid4

from desktop_fixtures import running, close_new, sample_pdf
from relay.budget import Budget
from relay.desktop_bridge import check,location
from relay.im import Link


def fresh_calculator(folder,assets):
    if running("Calculator") or running("TextEdit"):
        raise RuntimeError("Existing application detected. No window touched.")
    with subprocess.Popen([assets/"swift-out/relay-planner"],cwd=folder,stdin=-1,stdout=-1,stderr=-3,
                          env={"PATH":"/usr/bin:/bin","LANG":"en_US.UTF-8"}) as p:
        def step(action,value,stamp=None):
            p.stdin.write((json.dumps(dict(action=action,value=value,target="",stamp=stamp))+"\n").encode())
            p.stdin.flush()
            status=json.loads(p.stdout.readline())
            if "error" in status:
                raise ValueError(status["error"])
            w,h,n=status["frame"]
            assert 0<n<=1048576 and len(p.stdout.read(n))==n and w<h
            return status
        try:
            before=step("open","Calculator")
            clean=step("keys","C",before["stamp"])
            assert clean["display"].strip()=="0" and before["camera"]==clean["camera"]
            assert running("Calculator")=={clean["camera"][1]}
            return dict(camera=clean["camera"],size=clean["frame"][:2],displays=[
                "0","203|37*6-19","952|68*14","57|84-27","100|12.5*8"])
        finally:
            p.stdin.close()
            p.wait(timeout=4)


class Client:
    def __init__(self,home,port):
        self.home,self.port=home,port
        self.headers={"X-Calculator-Page":str(uuid4()),"X-Relay-View":"timeline","Content-Type":"application/json"}
        self.grant=None
        self.version="local"

    def api(self,route="state",**data):
        with closing(http.client.HTTPConnection("127.0.0.1",self.port,timeout=15)) as c:
            c.request("POST" if data else "GET","/api/"+route,json.dumps(data) if data else None,self.headers)
            r=c.getresponse()
            obj=json.loads(r.read())
            if r.status!=200:
                raise ValueError(f"{route} {r.status} {obj.get('error','')[:84]}")
            return obj

    def connect(self,paid=False):
        s=self.api()
        assert Path(s["personal"]["connectorHome"]).resolve()==self.home.resolve()
        assert s["operations"]["harness"]["name"]=="Pi Agent Core" and s["operations"]["desktop"]
        assert not s["personal"]["connections"] and not s["tickets"] and not s["operations"]["grant"]
        self.headers["X-Relay-Session"]=s["session"]
        if paid:
            self.api("model",provider="deepseek",source="saved",key="",text=True,visual=True,version="local")
            state=self.api()["operations"]["model"]
            assert state["model"]=="deepseek-flash" and state["visual"] and not state["requests"]
            self.version=state["version"]

    def decide(self,tid,review,choice):
        self.api("decision",request_id=uuid4().hex,id=tid,review=review,choice=choice)

    def end(self):
        grant=self.api()["operations"].get("grant")
        if grant:
            self.decide(0,grant,"end_operations")
        if self.version!="local":
            self.api("model",provider="local",version=self.version)
        state=self.api()["operations"]
        assert state["model"]["version"]=="local" and not state["grant"]

    def task(self,text,tools,*,dsh_once=None):
        start=time.monotonic()
        event=self.api("chat",mori=True,text=text,request_id=uuid4().hex,model_version=self.version)["event"]
        assert event
        reviewed=False
        while time.monotonic()-start<252:
            state=self.api()
            op=state["operations"]
            ticket=state["tickets"][-1]
            assert ticket["title"]==text
            assert op["model"]["version"]==self.version
            tid=ticket["id"]
            key=str(tid)
            if ticket["stage"]=="approval":
                assert not reviewed and ticket["prompt"]==text
                reviewed=True
                replies=next(r["replies"] for r in state["conversation"] if r["event"]==event)
                review=next(r["event"] for r in replies if r["status"]=="approval")
                tool=op["calls"][key][-1]["tool"]
                if dsh_once is not None:
                    assert tool=="delegate_agent" and ticket["agent"]=="dsh"
                    assert ticket["destination"]=="https://api.deepseek.com/anthropic" and op["delegations"][key]["mine"]
                    with dsh_once.open("x") as f:
                        f.write("granted once")
                    self.decide(tid,review,"approve")
                else:
                    assert not self.grant and ticket["agent"]=="freefall" and op["tasks"][key]["mine"]
                    assert tool in tools and tool in ("edit_document","use_calculator")
                    self.decide(tid,review,"plan_session")
                    self.grant=self.api()["operations"]["grant"]
                    assert self.grant
                continue
            if ticket["stage"] in ("queued","working"):
                time.sleep(.24)
                continue
            usage=op["usage"][key]
            calls=[x["tool"] for x in op["calls"][key] if x["status"]=="verified"]
            print(json.dumps(dict(id=tid,state=ticket["stage"],verified=calls,
                elapsed_ms=round(1000*(time.monotonic()-start)),usage=usage,pi=op["pi"][key]),
                ensure_ascii=False),flush=True)
            if ticket["stage"]!="done":
                raise ValueError(ticket["result"][:160])
            if any(k not in calls for k in tools):
                raise AssertionError((calls,op["calls"][key],ticket["result"][:120]))
            assert sum(o["ticket"]==tid and o["purpose"]=="result" and bool(o["published"]) for o in state["outbox"])==1
            assert all(s["state"]=="verified" for s in op["steps"] if s["ticket"]==tid)
            if dsh_once is not None:
                assert reviewed and usage["delegations"]==1 and not usage["images"]
            else:
                assert op["grant"]==self.grant
                if self.version!="local":
                    assert usage["visualPlans"]>=len(tools) and usage["visualChecks"]>=len(tools)
                    assert usage["images"] and usage["model"]==usage["visualModel"]=="deepseek-flash"
            return ticket["result"]
        raise TimeoutError


@contextmanager
def launch(home,assets,window,args):
    env={k:os.environ[k] for k in ("HOME","LANG","PATH","TMPDIR") if k in os.environ}
    env.update(RELAY_DESKTOP_ASSETS=str(assets))
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0))
        port=sock.getsockname()[1]
    cmd=[sys.executable,"-B","-m","relay","--home",home,"--port",str(port),"--desktop"]
    if args.deepseek:
        cmd+=["--credentials-home",args.credentials_home.resolve()]
        env.update(RELAY_BUDGET_FILE=str(args.ledger.resolve()),RELAY_BUDGET_MICRO_CNY=str(args.cap_micro_cny))
    if window:
        env["RELAY_ACCEPTANCE_WINDOW"]=json.dumps(window)
    with subprocess.Popen(cmd,env=env,stdin=-3) as server:
        try:
            start=time.monotonic()
            while not (home/"port").exists():
                if server.poll() is not None or time.monotonic()-start>90:
                    raise RuntimeError("desktop unavailable")
                time.sleep(.2)
            client=Client(home,port)
            client.connect(args.deepseek)
            print("Cold launch ms",round((time.monotonic()-start)*1000),flush=True)
            try:
                yield client
            finally:
                client.end()
        finally:
            if server.poll() is None:
                server.terminate()
                server.wait(timeout=12)


def main():
    if not __debug__:
        raise SystemExit("trial requires assertions")
    p=argparse.ArgumentParser()
    p.add_argument("--deepseek",action="store_true")
    p.add_argument("--credentials-home",type=Path)
    p.add_argument("--ledger",type=Path)
    p.add_argument("--cap-micro-cny",type=int)
    p.add_argument("--calculator-and-test-editor",action="store_true")
    p.add_argument("--dsh-budget-once",action="store_true")
    p.add_argument("--pdf-local",action="store_true")
    p.add_argument("--phone-local",action="store_true")
    args=p.parse_args()
    if args.deepseek and (not args.credentials_home or not args.ledger or not args.cap_micro_cny or
            args.pdf_local or args.phone_local or not (args.calculator_and_test_editor or args.dsh_budget_once)):
        p.error("DeepSeek requires an explicit test scenario, credentials scope, and a shared budget")
    if args.dsh_budget_once and not args.deepseek:
        p.error("DSH requires explicit DeepSeek approval")
    if sum(map(int,(args.pdf_local,args.calculator_and_test_editor,args.phone_local)))>1:
        p.error("Use separate disposable workspaces")
    os.umask(0o077)
    assets=location()
    check(assets,models=False)
    budget=Budget(args.ledger,args.cap_micro_cny) if args.deepseek else None
    if args.pdf_local or args.calculator_and_test_editor:
        subprocess.run([assets/"swift-out/relay-windows","--check-session"],check=True,timeout=6)
    if args.dsh_budget_once:
        mark=args.ledger.resolve().with_suffix(".dsh-once")
        if mark.exists():
            raise SystemExit("One-off review was already used")
    with tempfile.TemporaryDirectory(prefix="Relay-verify-") as tmp:
        home=Path(tmp).resolve()
        fixture=None
        if args.pdf_local:
            pdf=home/"Relay-sample.pdf"
            before=running("Preview")
            assert not running("TextEdit")
            sample_pdf(pdf)
        try:
            if args.calculator_and_test_editor:
                fixture=fresh_calculator(home,assets)
            with launch(home,assets,fixture,args) as c:
                if args.calculator_and_test_editor:
                    result=c.task("用计算器算出 37 乘以 6 再减 19 的结果",["use_calculator"])
                    assert re.search(r"计算器显示 203 \| 37 [×*] 6 [−-] 19",result)
                    print("Calculator verified · 203")
                    result=c.task("用计算器计算 68 × 14，把结果写进文本编辑，数字前加上「合计：」，并保存文档。",
                                  ["use_calculator","edit_document"])
                    assert re.search(r"计算器显示 952 \| 68 [×*] 14",result)
                    docs=list(home.glob("freefall/v-*/Relay-*.rtf"))
                    assert len(docs)==1 and not docs[0].is_symlink()
                    actual=subprocess.check_output(["/usr/bin/textutil","-convert","txt","-stdout",docs[0]],text=True)
                    assert actual.rstrip()=="合计：952"
                    print("Saved RTF independently verified · 952")
                if args.dsh_budget_once:
                    answer=c.task("请委托 DSH Worker 独立复核这份合成预算。车费 180 元，住宿 260 元，已退款 20 元，两人均摊。只返回净支出、人均和算式。",
                                  ["delegate_agent"],dsh_once=mark)
                    assert all(n in answer for n in ("420","210"))
                    print("DSH budget verified · 420 / 210")
                if args.pdf_local:
                    c.api("tools",kind="pdf",op="connect",confirm=True,path=str(pdf),request_id=uuid4().hex)
                    result=c.task("请在预览中查找我选的 PDF 的 BUDGET 页，核对后把本页的预算原文写进文本编辑并保存。",
                                  ["find_pdf","edit_document"])
                    docs=list(home.glob("freefall/v-*/Relay-*.rtf"))
                    assert "2/2" in result and len(docs)==1
                    actual=subprocess.check_output(["/usr/bin/textutil","-convert","txt","-stdout",docs[0]],text=True)
                    assert actual.rstrip()=="BUDGET - Stay 360 + Travel 90 = 450 CNY"
                    print("Preview to TextEdit verified locally · page 2/2 · 450")
                if args.phone_local:
                    pair=dict(kind="feishu",account="cli_local",owner="ou_owner")
                    c.api("channel",op="pair",confirm=True,request_id=uuid4().hex,**pair)
                    link=Link(home,c.port,**pair)
                    for i,(question,expected) in enumerate([("11+7","18"),("再加上 9","27")]):
                        assert link.receive("om_local_"+str(i),int(time.time()),question)
                        deadline=time.monotonic()+60
                        while time.monotonic()<deadline:
                            msg=link.call("take")
                            if msg:
                                assert expected in msg["text"]
                                link.call("ack",id=msg["id"],token=msg["token"],accepted=True)
                                break
                            time.sleep(.2)
                        else:
                            raise TimeoutError
                    c.api("channel",op="revoke",id=link.pair,request_id=uuid4().hex)
                    assert not c.api()["channels"]["pairs"]
                    print("Local paired private channel · real Qwen + Pi · 18 then 27")
        finally:
            if budget:
                print("Combined budget",budget.status(),flush=True)
            if args.pdf_local:
                close_new(before,"Preview",pdf)
            if fixture:
                close_new(set(),"Calculator",pid=fixture["camera"][1])
            if fixture or args.pdf_local:
                for doc in home.glob("freefall/v-*/Relay-*.rtf"):
                    close_new(set(),"TextEdit",doc)
        print("Temporary services and owned windows closed")


if __name__=="__main__":
    main()

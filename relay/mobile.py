"""Optional user-started channel processes. No credentials or message bodies in SQLite."""
import atexit
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import threading

from .channels import live

ROOT=Path(__file__).resolve().parents[1]
TEXT={"starting":"正在连接","waiting":"已启动，等待本人私聊","active":"正在接收",
      "retry":"暂未连通，稍后重试","stopped":"已停止","failed":"连接器已退出，请核对机器人身份与权限"}


class Mobile:
    def __init__(self,server):
        self.server=server
        self.jobs={}
        self.version=0
        atexit.register(self.close)

    def status(self,pid):
        handle,state=self.jobs.get(pid,(None,None))
        return dict(runtime=TEXT.get(state),running=bool(handle and handle.poll() is None))

    def run(self,pair,token):
        pid=pair["id"]
        if self.status(pid)["running"]:
            raise ValueError("该连接器已经在此运行。")
        if not isinstance(token,str) or len(token)>4000 or any(x in token for x in ("\r","\n","\x00")):
            raise ValueError("令牌格式无效。")
        if pair["kind"]=="feishu" and token or pair["kind"]!="feishu" and not token.strip():
            raise ValueError("请检查此账号的连接方式。")
        if not hasattr(self.server,"channel_token"):
            raise ValueError("请先启动完整工作区。")
        env={k:os.environ[k] for k in ("PATH","HOME","LANG","TMPDIR") if k in os.environ}
        cmd=[sys.executable,"-B","-u","-m","relay.connect",pair["kind"],"--managed",str(pid),
             "--home",str(self.server.engine.home),"--port",str(self.server.server_port),
             "--owner",pair["owner"],"--account",pair["account"]]
        proc=None
        try:
            proc=subprocess.Popen(cmd,cwd=ROOT,env=env,stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                                  stderr=subprocess.DEVNULL,start_new_session=True)
            proc.stdin.write((json.dumps(token)+"\n").encode())
            proc.stdin.flush()
        except OSError:
            if proc:
                self.terminate(proc)
                proc.stdout.close()
            raise ValueError("无法启动私聊连接器。") from None
        self.jobs[pid]=(proc,"starting")
        self.version+=1
        threading.Thread(target=self.read,args=(pid,proc),daemon=True).start()

    def read(self,pid,proc):
        try:
            for line in proc.stdout:
                stage={b"waiting\n":"waiting",b"active\n":"active",b"retry\n":"retry"}.get(line)
                if not stage:
                    continue
                with self.server.engine.lock:
                    current,prev=self.jobs.get(pid,(None,None))
                    if current is proc and stage!=prev:
                        self.jobs[pid]=(proc,stage)
                        self.version+=1
        finally:
            proc.stdout.close()
            proc.wait()
            with self.server.engine.lock:
                if self.jobs.get(pid,(None,))[0] is proc:
                    proc.stdin.close()
                    self.jobs[pid]=(None,"failed")
                    self.version+=1

    @staticmethod
    def terminate(proc):
        if proc.poll() is None:
            try:
                os.killpg(proc.pid,signal.SIGTERM)
                proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(proc.pid,signal.SIGKILL)
                except ProcessLookupError:
                    pass
            except ProcessLookupError:
                pass
        proc.wait()
        try:
            proc.stdin.close()
        except BrokenPipeError:
            pass

    def stop(self,pid):
        proc=self.jobs.pop(pid,(None,))[0]
        if proc:
            self.terminate(proc)
        self.jobs[pid]=(None,"stopped")
        self.version+=1

    def close(self):
        for pid,_ in list(self.jobs.items()):
            self.stop(pid)


def manage(server,d):
    e=server.engine
    with e.lock:
        pair=live(e,d.get("id"))
        if (d.get("confirm") is not True or any(d.get(k)!=pair[k] for k in ("owner","kind","account"))
                or d.get("op") not in ("start","stop") or getattr(e,"isolated",False)):
            raise ValueError("请从原工作区确认频道和接收人。")
        if not hasattr(e,"mobile"):
            e.mobile=Mobile(server)
        if d["op"]=="start":
            e.mobile.run(pair,d.get("token",""))
        else:
            e.mobile.stop(pair["id"])

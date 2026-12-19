"""Opt-in Relay desktop workspace. The desktop bridge uses private stdio."""

import sys, json, secrets, threading, subprocess, queue
from pathlib import Path
from http.server import ThreadingHTTPServer
from relay import server
from relay.desktop import DesktopEngine, DesktopHandler

def main():
    calc=sys.argv[1]
    idle=int(sys.argv[2])
    personal=sys.argv[3]=='personal'
    gateway=personal or sys.argv[3]=='gateway'
    planning=gateway or sys.argv[3]=='planner'
    operate=planning or sys.argv[3]=='operate'
    workspace=operate or sys.argv[3]=='workspace'
    output=threading.Lock()
    def notify(**msg):
        with output: print(json.dumps(msg),flush=True)

    # Only one Freefall client may share the Brain at a time. Text work can run
    # alongside it. Route replies by job, never by completion order.
    waiting={}
    def replies():
        for raw in sys.stdin:
            reply=json.loads(raw)
            receiver=waiting.get(reply['id'])
            if receiver and reply.get('progress') and planning:
                http.engine.progress(reply)
            elif receiver: receiver.put(reply)
        for receiver in list(waiting.values()):
            receiver.put(dict(ok=False,body='模型服务已停止。'))

    def send_job(tid,**data):
        receiver=waiting[tid]=queue.Queue()
        notify(id=tid,**data)
        return receiver

    def read_job(tid,receiver):
        try: return receiver.get(timeout=165 if planning else 110)
        except queue.Empty:
            notify(stop=tid)
            raise ValueError('本次请求超时，未自动重试。') from None
        finally: waiting.pop(tid,None)

    def inspect_window(*args):
        try:
            res=subprocess.run([calc,*args],capture_output=True,timeout=5,check=True)
            return json.loads(res.stdout)
        except subprocess.CalledProcessError as exc:
            if b"screen_permission" in exc.stderr:
                raise ValueError("无法列出窗口，请检查屏幕录制权限。") from None
            if b"calculator_unavailable" in exc.stderr:
                raise ValueError("请先显示一个系统计算器窗口，或在输入框上方选择窗口。") from None
            raise ValueError("窗口已关闭或不可见，请刷新列表。") from None
        except (subprocess.SubprocessError,OSError,ValueError):
            raise ValueError("暂时无法读取窗口信息，请重试。") from None

    class Bridge:
        association = personal
        local_target = "Mori · 本页模型授权" if gateway else "Qwen3-VL-2B · 仅本机文本" if workspace else None
        screen_target = "Freefall · 计算器与测试文档" if gateway else "Freefall Planner · 本机 Qwen3-VL-2B · 计算器与测试文档" if planning else "Freefall · 本机窗口问答与限定操作" if operate else "Qwen3-VL-2B · 本机单窗口 · 只读与指引"

        def identify(self):
            return inspect_window('--identify')

        def windows(self):
            listing=inspect_window('--list')
            if planning:
                listing['items']=[x for x in listing['items'] if x['bundle']=='com.apple.calculator']
                listing['apps']=['计算器']
            return listing

        def verify(self,window):
            return inspect_window('--verify',window['bundle'],*map(str,window['id']))

        dispatch = staticmethod(send_job)
        receive = staticmethod(read_job)

        def stop(self, tid):
            notify(stop=tid)

        def cancel(self, grant):
            notify(cancel=grant)

    class Handler(DesktopHandler):
        def do_GET(self):
            if self.path in ('/?calculator=2','/?relay=3','/?relay=4') or (operate and self.path=='/?relay=5') or (planning and self.path in ('/?relay=6','/?relay=7','/?relay=8','/?relay=9','/?relay=10')):
                self.path='/'
            super().do_GET()

    with ThreadingHTTPServer(('127.0.0.1',int(sys.argv[4])),Handler) as http:
        if operate:
            from relay.operations import OperationsEngine
            from relay.autonomy import MoriEngine
            if gateway:
                import pwd, os
                from relay.model_gateway import Gateway
                config_home=Path(pwd.getpwuid(os.getuid()).pw_dir)/'.relay'
                ceiling = int(sys.argv[5]) if len(sys.argv)>5 else None
                home=Path(os.environ['RELAY_HOME']) if personal else Path.home()/'relay'
                if personal:
                    import fcntl
                    os.umask(0o077)
                    home.mkdir(parents=True,exist_ok=True,mode=0o700)
                    lock=(home/'service.lock').open('a')
                    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
                http.engine=MoriEngine(home,Bridge(),idle=idle,gateway=Gateway(config_home,ceiling=ceiling,prefer_deepseek=personal),isolated=not personal)
            else:
                cls=MoriEngine if planning else OperationsEngine
                http.engine=cls(Path.home()/'relay',Bridge(),idle=idle)
        else:
            http.engine=DesktopEngine(Path.home()/'relay',Bridge(),idle=idle,isolated=True,calculator_only=not workspace)
        http.session=secrets.token_urlsafe(32)
        http.source_token=secrets.token_urlsafe(32)
        if personal:
            token=home/'source-token'
            if not token.exists():
                token.write_text(http.source_token)
            http.source_token=token.read_text().strip()
            if len(http.source_token)<32:
                raise SystemExit("事件源令牌过短。")
            (home/'port').write_text(str(http.server_port))
            threading.Thread(target=server.app_worker,args=(http.engine,threading.Event()),daemon=True).start()
        threading.Thread(target=replies,daemon=True).start()
        for tick in ([True,False,False] if workspace else [False]):
            threading.Thread(target=server.worker,args=(http.engine,threading.Event(),tick),daemon=True).start()
        notify(ready=True)
        http.serve_forever()


if __name__=="__main__":
    main()

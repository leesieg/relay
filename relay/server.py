import fcntl
import hmac
import json
import logging
import os
import re
import secrets
import sqlite3
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import actions, timeline, workspace_proof, channels
from .engine import Engine

WEB = Path(__file__).with_name("web")
ASSETS = {"/controls.js": ("controls.js","text/javascript"), "/workspace.js": ("workspace.js","text/javascript"), "/personal.js": ("personal.js","text/javascript"), "/personal.css": ("personal.css","text/css"),
          "/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"),
          "/calculator.js": ("calculator.js", "text/javascript"),
          "/conversation.js": ("conversation.js", "text/javascript"),
          "/calendar.js": ("calendar.js", "text/javascript"), "/visual.js": ("visual.js", "text/javascript"),
          "/base.css": ("base.css", "text/css"), "/app.css": ("app.css", "text/css")}
for mark in ("dsh.png", "devin.svg", "openai.svg", "grok.svg", "claude-code.svg", "ollama.svg"):
    ASSETS["/marks/" + mark] = ("marks/" + mark, "image/png" if mark.endswith(".png") else "image/svg+xml")


class Handler(BaseHTTPRequestHandler):
    server_version = "Relay/1"

    def log_message(self, *args):
        pass

    def respond(self, code, data, mime="application/json", etag=None):
        body = data if isinstance(data, bytes) else json.dumps(data, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", mime if mime.startswith("image/") else mime + "; charset=utf-8")
        self.send_header("Cache-Control", "private, max-age=86400" if mime.startswith("image/") else "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self' 'unsafe-inline'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
        self.send_header("Content-Length", str(len(body)))
        if etag:
            self.send_header("ETag", etag)
        self.end_headers()
        self.wfile.write(body)

    def trusted(self):
        host = self.headers.get("Host", "")
        port = self.server.server_port
        origin = self.headers.get("Origin", f"http://{host}")
        site = self.headers.get("Sec-Fetch-Site")
        # A local desktop preview rewrites Host to the target but preserves the
        # browser's Origin. Trust only its explicitly pinned loopback origin.
        preview = site=="same-origin" and origin==getattr(self.server,"preview_origin",None)
        return host in (f"127.0.0.1:{port}", f"localhost:{port}") and site!="cross-site" and (origin==f"http://{host}" or preview)

    def do_GET(self):
        if not self.trusted():
            return self.respond(403, {"error": "只能从本机同源访问。"})
        if self.path in ASSETS:
            name, mime = ASSETS[self.path]
            return self.respond(200, (WEB / name).read_bytes(), mime)
        review_path = re.fullmatch(r"/api/reviews/([1-9][0-9]{0,17})",self.path)
        if review_path:
            if not hmac.compare_digest(self.headers.get("X-Relay-Session","").encode(),self.server.session.encode()):
                return self.respond(403, {"error":"页面已过期，请刷新页面。"})
            review = self.server.engine.review(int(review_path[1]))
            if not review:
                return self.respond(404, {"error":"没有这次审批的原文记录。"})
            if review["agent"] == "action":
                review["prompt"] = actions.display(json.loads(review["prompt"]))
            return self.respond(200,review)
        if self.path == "/api/state":
            engine = self.server.engine
            with engine.lock:
                tag = f'"{self.server.session[:8]}-{engine.midnight()}-{engine.now//60}-{engine.db.total_changes}-{engine.dsh.revision}"'
                if hasattr(engine,"mobile"):
                    tag=tag[:-1]+f'-{engine.mobile.version}"'
                if getattr(engine,"gateway",None):
                    page = getattr(engine.client,"page",None)
                    scope = engine.gateway.current(page)
                    tag = tag[:-1]+"-"+(scope.version if scope else "local")+'"'
                feed = self.headers.get("X-Relay-View") == "timeline"
                if feed:
                    tag = tag[:-1]+'-timeline"'
                cached = self.headers.get("If-None-Match")==tag
                state = None if cached else engine.state()
            if cached:
                return self.respond(304, b"", etag=tag)
            if feed:
                timeline.for_browser(state)
            state["session"] = self.server.session
            if self.headers.get("X-Relay-Bridge") == "telegram":
                state["workspace_proof"] = workspace_proof(self.server.source_token, self.server.session)
            return self.respond(200, state, etag=tag)
        if self.path == "/favicon.ico":
            return self.respond(204, b"")
        self.respond(404, {"error": "入口不存在。"})

    def do_POST(self):
        if not self.trusted():
            return self.respond(403, {"error": "拒绝跨站操作。"})
        channel = self.path == "/api/channel-link"
        source = self.path == "/api/events"
        supplied = self.headers.get("Authorization", "") if source else self.headers.get("X-Relay-Session", "")
        expected = "Bearer " + self.server.source_token if source else self.server.session
        if not channel and not hmac.compare_digest(supplied.encode(), expected.encode()):
            return self.respond(403, {"error": "凭据已失效，请刷新页面或检查事件源令牌。"})
        if self.headers.get_content_type() != "application/json":
            return self.respond(415, {"error": "仅接受 JSON。"})
        try:
            n = int(self.headers.get("Content-Length", "0"))
            if not 0 < n <= 120000:
                return self.respond(413, {"error": "数据为空或过大。"})
            d = json.loads(self.rfile.read(n))
            if not isinstance(d, dict):
                raise ValueError("需要 JSON 对象。")
            engine = self.server.engine
            if self.path=="/api/channel-runtime":
                from .mobile import manage
                manage(self.server,d)
                return self.respond(200,{"ok":True})
            if channel:
                try:
                    reply=channels.handle(self.server,d,self.headers.get("X-Relay-Signature",""))
                except PermissionError:
                    return self.respond(403,{"error":"连接器授权已失效。请核对工作区和配对。"})
                return self.respond(200,reply)
            if source:
                with engine.tx():
                    engine.external(d)
            elif self.path == "/api/credentials/dsh":
                # No command ledger, chat event, or retry payload for secrets.
                if d.get("op") == "verify":
                    engine.dsh.verify()
                else:
                    with engine.lock:
                        if d.get("op") == "save":
                            engine.dsh.save(d.get("key"))
                        elif d.get("op") == "forget":
                            engine.dsh.forget()
                        else:
                            raise ValueError("未知的凭据操作。")
            elif self.path == "/api/apps":
                return self.respond(200,engine.app_request(d))
            elif self.path == "/api/displayed":
                engine.displayed(d.get("ids"))
            elif self.path.startswith("/api/"):
                result = engine.command(self.path[5:], d)
                if self.path == "/api/chat" and result:
                    return self.respond(200, {"ok":True, **result})
            else:
                return self.respond(404, {"error": "入口不存在。"})
            self.respond(200, {"ok": True})
        except (ValueError, TypeError, OverflowError, sqlite3.InterfaceError, sqlite3.ProgrammingError) as exc:
            self.respond(400, {"error": str(exc) if isinstance(exc, ValueError) else "字段格式无效。"})
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception:
            logging.exception("Request failed")
            self.respond(500, {"error": "内核未能保存操作，请检查终端日志。"})


def app_worker(engine, stop):
    while not stop.is_set():
        try:
            engine.sync_apps()
        except Exception:
            logging.error("Application refresh failed. No data logged.")
        stop.wait(30)


def worker(engine, stop, tick=False):
    while not stop.is_set():
        try:
            if tick:
                engine.tick()
            else:
                job = engine.claim()
                if job:
                    try:
                        result = engine.execute(job)
                        ok = True
                    except (ValueError, OSError) as exc:
                        result, ok = str(exc), False
                    except Exception:
                        logging.exception("Unexpected executor error on ticket %s",job["id"])
                        result, ok = "执行者意外中断，无法确认结果。请先检查原服务；没有自动重放。", False
                    with engine.tx():
                        engine.finish(job["id"], result, ok, attempt=job["attempt"])
                    continue
        except Exception:
            logging.exception("Scheduler or worker failed")
        stop.wait(0.5 if not tick else 1)


def serve(home, port, open_browser=False, *, agent=False, credentials=None):
    home = Path(home).expanduser()
    preview=os.getenv("RELAY_PREVIEW_ORIGIN")
    if preview and not re.fullmatch(r"http://(?:127\.0\.0\.1|localhost):[1-9][0-9]{0,4}",preview):
        raise SystemExit("预览来源必须是明确的本机 HTTP 端口。")
    os.umask(0o077)
    home.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (home / "service.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            if open_browser and (home/"port").is_file():
                current=int((home/"port").read_text())
                if 0<current<=65535:
                    webbrowser.open(f"http://127.0.0.1:{current}")
                    return
            raise SystemExit("这个数据目录已有 Relay 实例在运行。") from None
        handler=Handler
        if agent:
            from .desktop import DesktopHandler
            from .admin import startup
            handler=DesktopHandler
        with ThreadingHTTPServer(("127.0.0.1", port), handler) as server:
            server.preview_origin=preview
            server.engine = startup(home,credentials or home) if agent else Engine(home)
            token = home / "source-token"
            if not token.exists():
                token.write_text(secrets.token_urlsafe(32))
            server.source_token = token.read_text().strip()
            if len(server.source_token) < 32:
                raise SystemExit("事件源令牌过短。请在本机配置至少 32 个随机字符。")
            channels.setup(server,home)
            server.session = secrets.token_urlsafe(32)
            (home/"port").write_text(str(server.server_port))
            stop = threading.Event()
            threading.Thread(target=app_worker, args=(server.engine,stop), daemon=True).start()
            for is_timer in (True, False, False):
                threading.Thread(target=worker, args=(server.engine, stop, is_timer), daemon=True).start()
            print(f"Relay · http://127.0.0.1:{server.server_port}  |  {home}  |  Ctrl+C 停止", flush=True)
            if open_browser:
                webbrowser.open(f"http://127.0.0.1:{server.server_port}")
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass
            finally:
                stop.set()
                if hasattr(server.engine,"mobile"):
                    server.engine.mobile.close()

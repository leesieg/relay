"""A one-shot, text-only DSH worker using the current DeepSeek grant."""
import hmac
import http.client
import json
import os
import secrets
import subprocess
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from . import dsh
from .model_gateway import MAX_RESPONSE, PROVIDERS

LIMIT = 1600
INSTRUCTIONS = ("你是用户委托的独立 DSH Worker。直接完成消息中的文字任务，使用用户的语言。"
                "没有桌面、文件、联网搜索或其他工具权限。不要再转交任务。")


def approved_payload(data, prompt):
    # DSH may append runtime context, working paths, session logs or plugins.
    # Build a fresh allowlisted request from the reviewed text alone.
    messages = data.get("messages")
    if (not isinstance(messages, list) or len(messages) != 1 or messages[0].get("role") != "user"
            or data.get("tools") or data.get("stream") is not True):
        raise ValueError("DSH 请求超出单次文字委托范围。")
    parts = messages[0].get("content")
    if not parts or parts[0] != dict(type="text", text=prompt):
        raise ValueError("DSH 提交的文字与审批原文不一致。")
    return json.dumps(dict(model=PROVIDERS["deepseek"].model, system=INSTRUCTIONS,
        messages=[dict(role="user", content=prompt)], stream=True, max_tokens=LIMIT,
        thinking=dict(type="disabled")), ensure_ascii=False).encode()


def stream_receipt(raw):
    usage, parts, reason, complete = {}, [], None, False
    for line in raw.splitlines():
        if not line.startswith(b"data:"):
            continue
        event = json.loads(line[5:])
        kind = event["type"]
        if kind == "message_start":
            usage.update(event["message"]["usage"])
        elif kind == "content_block_delta" and event["delta"]["type"] == "text_delta":
            parts.append(event["delta"]["text"])
        elif kind == "content_block_start" and event["content_block"]["type"] == "tool_use":
            raise ValueError(dsh.NO_ANSWER)
        elif kind == "message_delta":
            reason = event["delta"].get("stop_reason") or reason
            usage.update(event.get("usage", {}))
        elif kind == "message_stop":
            complete = True
        elif kind == "error":
            raise ValueError("DSH 上游服务中断。")
    answer = "".join(parts).strip()
    if not complete or reason != "end_turn" or not answer or dsh.tool_transcript(answer):
        raise ValueError("DSH 回答不完整，未自动重试。")
    tokens = sum(usage.get(k, 0) for k in ("input_tokens","cache_read_input_tokens","cache_creation_input_tokens"))
    return answer, tokens, usage["output_tokens"]


def forward(payload, access, meter, check):
    hold = 2*(len(payload)+2048) + 8*LIMIT
    check()
    key = access.reserve(hold, meter)
    conn = http.client.HTTPSConnection(PROVIDERS["deepseek"].host, timeout=40)
    try:
        conn.request("POST", "/anthropic/v1/messages", payload, headers={
            "Content-Type":"application/json", "anthropic-version":"2023-06-01", "x-api-key":key})
        res = conn.getresponse()
        if res.status != 200:
            raise ValueError(f"DSH 的 DeepSeek 请求返回 HTTP {res.status}，未自动重试。")
        raw = res.read(MAX_RESPONSE+1)
    finally:
        conn.close()
    if len(raw)>MAX_RESPONSE:
        raise ValueError("DSH 回复超过大小限制。")
    answer, inp, out = stream_receipt(raw)
    access.settle(hold, meter, inp, out)
    check()
    return raw, answer


def execute(path, prompt, access, meter, check):
    if (not path or dsh.executable()!=path or dsh.endpoint()!=dsh.OFFICIAL
            or access.provider!=PROVIDERS["deepseek"]):
        raise ValueError("DSH 目标已变更，请重新确认。")
    token = secrets.token_hex(32)
    sent = threading.Event()
    answers, errors = [], []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            if (self.path!="/v1/messages" or self.headers.get("Origin") or sent.is_set()
                    or not hmac.compare_digest(self.headers.get("x-api-key","").encode(), token.encode())):
                return self.send_error(403)
            sent.set()
            try:
                self.connection.settimeout(5)
                length = int(self.headers.get("Content-Length","0"))
                if not 0 < length <= 256000:
                    raise ValueError("DSH 请求长度无效。")
                payload = approved_payload(json.loads(self.rfile.read(length)), prompt)
                raw, answer = forward(payload, access, meter, check)
                answers.append(answer)
                self.send_response(200)
                self.send_header("Content-Type","text/event-stream")
                self.send_header("Content-Length",str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
            except (ValueError, TypeError, KeyError, AttributeError, IndexError, OSError,
                    RecursionError, http.client.HTTPException) as exc:
                errors.append(str(exc) if type(exc) is ValueError else "DSH 连接中断或回执格式无效。")
                self.send_error(502)

    check()
    with tempfile.TemporaryDirectory(prefix="relay-dsh-") as work, HTTPServer(("127.0.0.1",0),Handler) as server:
        env = dict(HOME=work, TMPDIR=work, PATH=os.environ.get("PATH",os.defpath),
                   DSH_HOME=str(Path(work)/".dsh"), DSH_PERMISSION_MODE="read-only", DSH_TELEMETRY_MODE="DISABLED",
                   DEEPSEEK_BASE_URL=f"http://127.0.0.1:{server.server_port}", DEEPSEEK_API_KEY=token)
        cmd = [path, "headless", "--patch", str(Path(__file__).with_name("text-only.yml")), "--json", "-"]
        thread = threading.Thread(target=server.serve_forever, args=(0.05,), daemon=True)
        thread.start()
        try:
            result = subprocess.run(cmd, input=prompt.encode(), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                    cwd=work, env=env, timeout=65)
        except subprocess.TimeoutExpired:
            raise ValueError("DSH 执行超时，未自动重试。") from None
        finally:
            server.shutdown()
            thread.join(timeout=1)
    check()
    if errors:
        raise ValueError(errors[0])
    if result.returncode or len(answers)!=1 or len(result.stdout)>MAX_RESPONSE:
        raise ValueError("DSH 没有返回可核验的交付结果，未重试。")
    try:
        events = [json.loads(line) for line in result.stdout.splitlines() if line.strip()]
        final = events[-1]
        turn = next((e for e in reversed(events) if e.get("type")=="status" and e.get("phase")=="turn_end"), {})
        reason = final.get("reason") or turn.get("reason") or {}
        if (final["type"]=="final" and reason.get("kind")=="completed"
                and final["text"].strip()==answers[0]):
            meter["delegations"] = 1
            return answers[0]
    except (ValueError, TypeError, KeyError, IndexError, AttributeError):
        pass
    raise ValueError("DSH 最终回报与模型完成回执不一致，请核查。")

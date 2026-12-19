"""One bounded stdio connection per Pi attempt. No provider keys or inherited user environment."""
import json
import os
import select
import shutil
import subprocess
import time
from pathlib import Path

from . import mori
from .engine import text

ROOT = Path(__file__).resolve().with_name("pi")
VERSION = "1.10.0"
READY = {"type": "ready", "version": VERSION}
DEFER = object()
UNAVAILABLE = "Pi Agent Core 未就绪，请检查 Node 版本并在项目根目录运行 npm ci --prefix relay/pi --ignore-scripts。"
INTERRUPTED = "Pi 执行中断或响应无效。请核对已执行的操作，未自动重试。"
LIMIT = 1024 * 1024


def command():
    node = shutil.which("node")
    if not node:
        raise ValueError(UNAVAILABLE)
    return [node, "--permission", "--allow-fs-read="+str(ROOT), str(ROOT / "worker.mjs")]


def preflight():
    try:
        result = subprocess.run(command()+["--check"], env={}, cwd=ROOT, stdin=subprocess.DEVNULL,
                                capture_output=True, timeout=12, check=True)
        if json.loads(result.stdout) != READY:
            raise ValueError
    except (ValueError, OSError, subprocess.SubprocessError):
        raise ValueError(UNAVAILABLE) from None


def read_frame(worker, deadline):
    # Each side sends exactly one frame and waits for its peer. Poll the pipe
    # directly so a hung worker cannot hold a Relay thread indefinitely.
    data = bytearray()
    deadline = min(time.monotonic()+12, deadline)
    while len(data) < LIMIT:
        timeout = deadline-time.monotonic()
        if timeout <= 0 or not select.select([worker.stdout], [], [], timeout)[0]:
            break
        chunk = os.read(worker.stdout.fileno(), min(65536, LIMIT-len(data)))
        if not chunk:
            break
        data.extend(chunk)
        if data.endswith(b"\n"):
            try:
                frame = json.loads(data, object_pairs_hook=mori.unique_object)
            except (ValueError, RecursionError):
                break
            if isinstance(frame, dict):
                return frame
            break
    raise ValueError(INTERRUPTED)


def write_frame(worker, data):
    raw = json.dumps(data, ensure_ascii=False, allow_nan=False).encode() + b"\n"
    if len(raw) > LIMIT:
        raise ValueError(INTERRUPTED)
    deadline = time.monotonic()+12
    view = memoryview(raw)
    while view:
        timeout = deadline-time.monotonic()
        if timeout <= 0 or not select.select([], [worker.stdin], [], timeout)[1]:
            raise ValueError(INTERRUPTED)
        # A write of at most PIPE_BUF fits once select reports a writable pipe.
        view = view[os.write(worker.stdin.fileno(), view[:select.PIPE_BUF]):]


class PiSession:
    """Transient Pi checkpoint, restricted to the original ticket and authorization."""
    def __init__(self):
        self.worker = None
        self.checkpoint = None
        self.starts = 0
        self.requests = 0

    def close(self):
        self.checkpoint = None
        worker = self.worker
        if worker is not None and worker.poll() is None:
            worker.kill()

    def execute(self, run, check, model, tool):
        check()
        if self.worker is not None or bool(self.checkpoint) != bool(run.policy.pending):
            raise ValueError(INTERRUPTED)
        try:
            with subprocess.Popen(command(), cwd=ROOT, env={}, stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as worker:
                self.worker = worker
                try:
                    if read_frame(worker, run.deadline) != READY:
                        raise ValueError(UNAVAILABLE)
                    self.starts += 1
                    check()
                    result = self._exchange(worker, run, check, model, tool)
                    worker.stdin.close()
                    if worker.wait(timeout=3) != 0:
                        raise ValueError(INTERRUPTED)
                    check()
                    return result
                finally:
                    if worker.poll() is None:
                        worker.kill()
                    self.worker = None
        except (BrokenPipeError, subprocess.SubprocessError):
            raise ValueError(INTERRUPTED) from None

    def _exchange(self, worker, run, check, model, tool):
        policy = run.policy
        write_frame(worker, dict(task=policy.task, tools=policy.tools, model=run.meter["model"],
                                 checkpoint=self.checkpoint))
        self.checkpoint = None
        final = None
        # Service callbacks only. Pi decides when to call the model, execute a
        # tool, append its result and end. Never replay a failed callback.
        while True:
            frame = read_frame(worker, run.deadline)
            check()
            kind = frame.get("type")
            if final is not None:
                if kind == "pause" and final is DEFER and isinstance(frame.get("checkpoint"), list):
                    self.checkpoint = frame["checkpoint"]
                    return DEFER
                if kind == "done" and isinstance(final, str):
                    return policy.response(final)
                raise ValueError(INTERRUPTED)
            if kind == "model":
                if self.requests >= 7 or policy.pending:
                    raise ValueError("本轮已达到规划上限或有未完成的调用，未自动重试。")
                self.requests += 1
                messages = policy.for_gateway(frame.get("messages"))
                before = run.meter.copy()
                reply = model(messages, policy.tools)
                check()
                message = reply.get("message")
                if isinstance(message, dict) and "tool_calls" not in message:
                    final = text(message.get("content"), 12000)
                    policy.trace.append(dict(tool="answer", status="completed"))
                    block = dict(type="text", text=final)
                else:
                    ident, name, args = policy.propose(message)
                    block = dict(type="toolCall", id=ident, name=name, arguments=args)
                write_frame(worker, dict(block=block, inputTokens=run.meter["input"]-before["input"],
                                         outputTokens=run.meter["output"]-before["output"]))
            elif kind == "tool":
                if not policy.pending or policy.pending != (frame.get("id"), frame.get("name"), frame.get("args")):
                    raise ValueError("Pi 工具请求与原始提议不一致，未执行。")
                _, name, args = policy.pending
                result = tool(name, args)
                check()
                if isinstance(result, dict):
                    write_frame(worker, dict(status="receipt", receipt=result,
                                             allowed=[t["function"]["name"] for t in policy.tools]))
                else:
                    final = result
                    write_frame(worker, dict(status="pause" if final is DEFER else "done"))
            else:
                raise ValueError(INTERRUPTED)

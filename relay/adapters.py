"""Bounded text assignments. Never interpret a model reply as a tool call."""
import hashlib
import json
import os
import shutil
import signal
import subprocess
import tempfile
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import ProxyHandler, Request, build_opener, urlopen

from . import dsh

ROOT = Path(__file__).resolve().parent
DEVIN_DESKTOP = "/Applications/Devin.app/Contents/Resources/app/extensions/windsurf/devin/bin/devin"
NAMES = {"codex": "Codex", "dsh": "DSH Worker", "devin": "Devin", "gpt": "GPT", "grok": "Grok", "cc": "Claude Code", "local": "本地模型"}
SETUP = {
    "codex": "安装并登录 Codex CLI。仅发送审批文本，不访问项目目录。",
    "dsh": "打开「团队 → DSH Worker → 配置接入」检查本机 CLI 和 API Key。隔离运行，不读取 DeepSeek 桌面登录凭据。",
    "devin": "安装 Devin CLI 并登录，或安装 Devin Desktop。",
    "gpt": "启动服务前设置 OPENAI_API_KEY，可用 RELAY_GPT_MODEL 指定模型。",
    "grok": "启动服务前设置 XAI_API_KEY，可用 RELAY_GROK_MODEL 指定模型。",
    "cc": "安装 Claude Code，并设置 ANTHROPIC_API_KEY。",
    "local": "在本机启动 Ollama，下载模型并设置 RELAY_OLLAMA_MODEL 为其名称。",
}


def executable(key):
    if key == "dsh":
        return dsh.executable()
    path = shutil.which({"cc": "claude"}.get(key, key))
    return path or (DEVIN_DESKTOP if key == "devin" and os.access(DEVIN_DESKTOP, os.X_OK) else None)


def available(key, config=None):
    if key == "dsh":
        return bool(executable(key) and (config or dsh.Config()).key and target(key) != BAD_GATEWAY)
    if key == "local":
        model = os.getenv("RELAY_OLLAMA_MODEL", "").strip().lower()
        # Cloud-tagged Ollama models can route through a loopback daemon.
        return bool(model) and not model.endswith((":cloud", "-cloud"))
    if key in ("gpt", "grok"):
        return bool(os.getenv({"gpt": "OPENAI_API_KEY", "grok": "XAI_API_KEY"}[key]))
    secret = {"cc":"ANTHROPIC_API_KEY"}.get(key)
    return bool(executable(key)) and (not secret or bool(os.getenv(secret)))


BAD_GATEWAY = "请检查 DSH 自定义网关地址。"
TARGET_CHANGED = "模型服务或审批内容已变化，未发出请求。请重新准备审批。"


def service(key):
    if key == "dsh":
        return dsh.endpoint(), "", ""
    return {
        "gpt": ("https://api.openai.com/v1/chat/completions", os.getenv("RELAY_GPT_MODEL", "gpt-4.1-mini"), "OPENAI_API_KEY"),
        "grok": ("https://api.x.ai/v1/responses", os.getenv("RELAY_GROK_MODEL", "grok-4.7"), "XAI_API_KEY"),
        "local": ("http://127.0.0.1:11434/v1/chat/completions", os.getenv("RELAY_OLLAMA_MODEL"), ""),
    }.get(key, ("", "", ""))


def target(key, resolved=None):
    """Use the same destination at review and execution. Never store private gateway URLs."""
    url, model, _ = resolved or service(key)
    if key == "dsh" and url != dsh.OFFICIAL:
        try:
            parsed = urlsplit(url)
            host = parsed.hostname
            if not host or parsed.scheme not in ("http", "https"):
                raise ValueError()
            if ":" in host:
                host = "["+host+"]"
            if parsed.port is not None:
                host += ":"+str(parsed.port)
        except ValueError:
            return BAD_GATEWAY
        fingerprint = hashlib.sha256(url.encode()).hexdigest()
        return f"DSH 自定义网关 {parsed.scheme}://{host} · 地址指纹 {fingerprint}"
    if url:
        return url + (" · "+model if model else "")
    return NAMES[key] + " CLI"


def generate(key, prompt, config=None, *, approved_target=None, approved_executable=None):
    resolved = service(key)
    destination = target(key, resolved)
    if destination == BAD_GATEWAY:
        raise ValueError(BAD_GATEWAY)
    if approved_target is not None and destination != approved_target:
        raise ValueError(TARGET_CHANGED)
    if not available(key, config):
        raise ValueError(SETUP[key])
    url, model, secret = resolved
    if key in ("gpt", "grok", "local"):
        body = {"model": model, "messages": [{"role": "user", "content": prompt}], "max_tokens": 2400}
        if key=="grok":
            body={"model":model,"input":prompt,"max_output_tokens":2400,"store":False,
                  "tools":[{"type":"web_search"},{"type":"x_search"}]}
        headers = {"Content-Type": "application/json"}
        if secret:
            headers["Authorization"] = "Bearer " + os.environ[secret]
        try:
            req = Request(url, json.dumps(body).encode(), headers)
            open_request=build_opener(ProxyHandler({})).open if key=="local" else urlopen
            with open_request(req, timeout=90) as r:
                payload=json.loads(r.read(2_000_000))
            if key=="grok":
                result="\n".join(p["text"] for m in payload["output"] if m.get("type")=="message"
                                 for p in m.get("content",[]) if p.get("type")=="output_text")
                urls=[u for u in payload.get("citations",[]) if isinstance(u,str) and u.startswith("https://")]
                if result and urls:
                    result+="\n\n检索来源：\n"+"\n".join(dict.fromkeys(urls))
                if result and payload.get("status")=="incomplete":
                    result+="\n（成员报告输出未完成）"
            else:
                result=payload["choices"][0]["message"]["content"]
        except HTTPError as exc:
            raise ValueError(f"{NAMES[key]} 返回 HTTP {exc.code}。请检查模型名称、凭据或额度。") from None
        except (URLError, OSError, ValueError, KeyError, IndexError, TypeError):
            raise ValueError(f"{NAMES[key]} 无法连接或未返回文本。请检查服务后重试。") from None
    else:
        env = {k: os.environ[k] for k in ("PATH", "HOME", "LANG", "TMPDIR", "HTTPS_PROXY", "HTTP_PROXY", "NO_PROXY") if k in os.environ}
        cmd = [executable(key)]
        if approved_executable is not None:
            if key!="codex" or not cmd[0] or os.path.realpath(cmd[0])!=approved_executable:
                raise ValueError(TARGET_CHANGED)
            cmd=[approved_executable]
        if key == "dsh":
            cmd += ["headless", "--patch", str(ROOT / "text-only.yml"), "-"]
            env.update(DSH_PERMISSION_MODE="read-only", DSH_TELEMETRY_MODE="DISABLED")
            env["PATH"] = str(Path(cmd[0]).parent) + os.pathsep + env.get("PATH", os.defpath)
            env["DEEPSEEK_API_KEY"] = (config or dsh.Config()).key
            env["DEEPSEEK_BASE_URL"] = url
        elif key == "codex":
            cmd += ["exec", "--ignore-user-config", "--ignore-rules", "--ephemeral", "--skip-git-repo-check",
                    "--sandbox", "read-only", "--disable", "apps", "--disable", "shell_tool",
                    "--disable", "multi_agent", "-c", 'web_search="disabled"', "-"]
        elif key == "cc":
            env["ANTHROPIC_API_KEY"] = os.environ["ANTHROPIC_API_KEY"]
            cmd += ["--bare", "--tools", "", "--strict-mcp-config", "--no-session-persistence", "-p"]
        else:
            cmd += ["--config", str(ROOT / "devin.json"), "--process-model", "in-process", "--permission-mode", "auto",
                    "--respect-workspace-trust", "false", "--prompt-file", "assignment.txt", "-p"]
        with tempfile.TemporaryDirectory(prefix="relay-work-") as work:
            if key == "dsh":
                env["DSH_HOME"] = str(Path(work) / ".dsh")
            if key == "devin":
                (Path(work) / "assignment.txt").write_text(prompt, encoding="utf-8")
            with subprocess.Popen(cmd, cwd=work, env=env, start_new_session=True, stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as proc:
                try:
                    raw, _ = proc.communicate(prompt.encode() if key != "devin" else b"", timeout=120)
                except subprocess.TimeoutExpired:
                    os.killpg(proc.pid, signal.SIGKILL)
                    proc.communicate()
                    raise ValueError("执行超过 120 秒，已停止本次调用；不会自动重复计费。") from None
                if proc.returncode:
                    if key == "dsh":
                        if proc.returncode == 127:
                            raise ValueError("找到了 dsh，但未能启动运行环境。请在能执行 dsh --version 的终端启动 Relay。")
                        raise ValueError(f"DSH Worker 调用失败（退出码 {proc.returncode}），没有自动重试。请在配置页核对凭据；若已验证，请检查模型额度、网络与 CLI 版本。")
                    raise ValueError(f"{NAMES[key]} 退出（{proc.returncode}）。{SETUP[key]}")
                if key == "dsh":
                    try:
                        result = raw.decode("utf-8")
                    except UnicodeDecodeError:
                        raise ValueError("DSH Worker 返回的不是有效 UTF-8 文本，未交付本次答复，也没有自动重试。") from None
                    if dsh.tool_transcript(result):
                        raise ValueError(dsh.NO_ANSWER)
                else:
                    result = raw.decode("utf-8", errors="replace")
    if not isinstance(result, str) or not result.strip():
        raise ValueError("成员没有返回可交付的文本。")
    result = result.strip()
    return result if len(result)<=40000 else result[:40000] + "\n（回报超过 40000 字，展示到此处。）"

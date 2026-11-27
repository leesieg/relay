"""Bounded text assignments. Never interpret a model reply as a tool call."""
import json
import os
import shutil
import signal
import subprocess
import tempfile
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import ProxyHandler, Request, build_opener, urlopen

ROOT = Path(__file__).resolve().parent
DEVIN_DESKTOP = "/Applications/Devin.app/Contents/Resources/app/extensions/windsurf/devin/bin/devin"
NAMES = {"dsh": "DSH Worker", "devin": "Devin", "gpt": "GPT", "grok": "Grok", "cc": "Claude Code", "local": "本地模型"}
SETUP = {
    "dsh": "安装 dsh，并在启动 Relay 前设置 DEEPSEEK_API_KEY。使用隔离的 headless 配置，不会读取桌面登录凭据。",
    "devin": "安装 Devin CLI 并登录，或安装 Devin Desktop。",
    "gpt": "启动服务前设置 OPENAI_API_KEY，可用 RELAY_GPT_MODEL 指定模型。",
    "grok": "启动服务前设置 XAI_API_KEY，可用 RELAY_GROK_MODEL 指定模型。",
    "cc": "安装 Claude Code，并设置 ANTHROPIC_API_KEY。",
    "local": "在本机启动 Ollama，下载模型并设置 RELAY_OLLAMA_MODEL 为其名称。",
}


def executable(key):
    path = shutil.which({"cc": "claude"}.get(key, key))
    return path or (DEVIN_DESKTOP if key == "devin" and os.access(DEVIN_DESKTOP, os.X_OK) else None)


def available(key):
    if key in ("gpt", "grok", "local"):
        return bool(os.getenv({"gpt": "OPENAI_API_KEY", "grok": "XAI_API_KEY", "local": "RELAY_OLLAMA_MODEL"}[key]))
    secret = {"cc":"ANTHROPIC_API_KEY","dsh":"DEEPSEEK_API_KEY"}.get(key)
    return bool(executable(key)) and (not secret or bool(os.getenv(secret)))


def generate(key, prompt):
    if not available(key):
        raise ValueError(SETUP[key])
    if key in ("gpt", "grok", "local"):
        url, model, secret = {
            "gpt": ("https://api.openai.com/v1/chat/completions", os.getenv("RELAY_GPT_MODEL", "gpt-4.1-mini"), "OPENAI_API_KEY"),
            "grok": ("https://api.x.ai/v1/responses", os.getenv("RELAY_GROK_MODEL", "grok-4.7"), "XAI_API_KEY"),
            "local": ("http://127.0.0.1:11434/v1/chat/completions", os.getenv("RELAY_OLLAMA_MODEL"), ""),
        }[key]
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
        if key == "dsh":
            cmd += ["headless", "--patch", str(ROOT / "text-only.yml"), "-"]
            env.update(DSH_PERMISSION_MODE="read-only", DSH_TELEMETRY_MODE="DISABLED")
            if os.getenv("DEEPSEEK_API_KEY"):
                env["DEEPSEEK_API_KEY"] = os.environ["DEEPSEEK_API_KEY"]
            if os.getenv("DEEPSEEK_BASE_URL"):
                env["DEEPSEEK_BASE_URL"] = os.environ["DEEPSEEK_BASE_URL"]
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
                    raise ValueError(f"{NAMES[key]} 退出（{proc.returncode}）。{SETUP[key]}")
                result = raw.decode("utf-8", errors="replace").strip()
    if not isinstance(result, str) or not result.strip():
        raise ValueError("成员没有返回可交付的文本。")
    result = result.strip()
    return result if len(result)<=40000 else result[:40000] + "\n（回报超过 40000 字，展示到此处。）"

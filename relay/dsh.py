"""Configuration and text-only output contract for the isolated DSH worker."""
import json
import os
import re
import shutil
import stat
import tempfile
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

OFFICIAL = "https://api.deepseek.com/anthropic"
NO_ANSWER = "DSH Worker 返回了工具调用标记，没有交付有效答复。Relay 没有执行该调用，也没有自动重试。"
_CALL_TAG = re.compile(r"</?[｜|]{1,2}DSML[｜|]{1,2}\s*(?:calls|function_calls|tool_calls|invoke|parameter)(?=[\s>/])")


def tool_transcript(text):
    if "DSML" not in text:
        return False
    fence = ""
    for line in text.splitlines():
        line = line.strip()
        if fence:
            if line.startswith(fence) and not line.strip(fence[0]):
                fence = ""
        elif line.startswith(("```", "~~~")):
            fence = line[:len(line)-len(line.lstrip(line[0]))]
        elif _CALL_TAG.match(line):
            return True
    return False


def executable():
    found = shutil.which("dsh")
    if found:
        return found
    # A desktop launch may not source nvm or Homebrew's shell initialization.
    bins = [Path("/opt/homebrew/bin"), Path("/usr/local/bin")]
    bins.extend(sorted((Path.home() / ".nvm/versions/node").glob("v*/bin"), reverse=True))
    return next((str(b / "dsh") for b in bins if (b / "dsh").is_file() and os.access(b / "dsh", os.X_OK)), None)


def endpoint():
    base = os.getenv("DEEPSEEK_BASE_URL", "").strip()
    return OFFICIAL if not base or base.rstrip("/") == OFFICIAL else base


def valid_key(value):
    if not isinstance(value, str) or not 1 <= len(value.strip()) <= 512:
        raise ValueError("请输入完整的 DeepSeek API Key。")
    key = value.strip()
    if not all("!" <= c <= "~" for c in key):
        raise ValueError("API Key 不能包含空格、换行或非 ASCII 字符。")
    return key


class Config:
    def __init__(self, home=None):
        self.path = Path(home) / "dsh-api.key" if home is not None else None
        self.saved = ""
        self.problem = ""
        self.revision = 0
        if self.path:
            try:
                info = self.path.lstat()
                if not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077 or info.st_uid != os.getuid() or info.st_size > 514:
                    raise ValueError()
                self.saved = valid_key(self.path.read_text(encoding="ascii"))
            except FileNotFoundError:
                pass
            except (OSError, ValueError):
                self.problem = "本机密钥文件不可用或权限不正确，请重新保存密钥。"

    @property
    def custom_endpoint(self):
        return endpoint() != OFFICIAL

    @property
    def key(self):
        # Never send a key entered for DeepSeek to a third-party gateway.
        return os.getenv("DEEPSEEK_API_KEY", "").strip() or ("" if self.custom_endpoint else self.saved)

    def status(self):
        env_key = bool(os.getenv("DEEPSEEK_API_KEY", "").strip())
        return {"cli": bool(executable()), "key_source": "environment" if env_key else "workspace" if self.key else "missing",
                "has_saved": bool(self.saved), "custom_endpoint": self.custom_endpoint, "problem": self.problem}

    def save(self, value):
        if self.custom_endpoint or os.getenv("DEEPSEEK_API_KEY", "").strip():
            raise ValueError("当前由启动环境管理。请在启动 Relay 的终端修改配置后重启。")
        key = valid_key(value)
        # mkstemp creates mode 0600 before writing; never store this in SQLite.
        fd, tmp = tempfile.mkstemp(dir=self.path.parent, prefix=".dsh-", suffix=".key")
        try:
            with os.fdopen(fd, "w", encoding="ascii") as out:
                out.write(key)
            os.replace(tmp, self.path)
        finally:
            Path(tmp).unlink(missing_ok=True)
        self.saved, self.problem = key, ""
        self.revision += 1

    def forget(self):
        self.path.unlink(missing_ok=True)
        self.saved, self.problem = "", ""
        self.revision += 1

    def verify(self):
        if self.custom_endpoint:
            raise ValueError("自定义端点请通过已审批的 @dsh 任务验证，不会将网关密钥发到官方接口。")
        key = valid_key(self.key)
        req = Request("https://api.deepseek.com/models", headers={"Authorization": "Bearer " + key})
        try:
            with build_opener(_NoRedirect()).open(req, timeout=10) as response:
                models = json.loads(response.read(131072))
            if not isinstance(models, dict) or not isinstance(models.get("data"), list) or not models["data"]:
                raise ValueError()
        except HTTPError as exc:
            why = {401: "密钥无效或已撤销，请检查后更换。", 403: "该密钥没有访问权限，请检查账号。", 402: "请检查账户余额。",
                   429: "请求受限，请稍后检查。"}.get(exc.code, "未能确认凭据，请检查服务或代理设置。")
            raise ValueError(f"DeepSeek 返回 HTTP {exc.code}：{why}") from None
        except (OSError, URLError, ValueError):
            raise ValueError("未取得官方模型列表，请检查网络或代理后重试；没有发起模型调用。") from None


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None

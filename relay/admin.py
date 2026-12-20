"""Local installation checks, isolated database snapshots, and optional user services."""
import fcntl
import hashlib
import json
import os
import plistlib
import shutil
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path

from .pi_runtime import VERSION, preflight
from .text_bridge import TextBridge

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = 4


def diagnosis(home, credentials):
    try:
        preflight()
        pi = VERSION
    except ValueError as exc:
        pi = str(exc)
    from .desktop_bridge import location,ready
    from . import clocks
    desktop = ROOT/"relay"/"desktop_bridge"/"start.mjs"
    bridge=TextBridge()
    return dict(python=sys.version.split()[0],sqlite=sqlite3.sqlite_version,schema=SCHEMA,
                platform=sys.platform,node=bool(shutil.which("node")),pi=pi,workspace=str(home),
                credentialScope="workspace" if credentials==home else "explicit",
                savedDeepSeekFile=(credentials/"dsh-api.key").is_file(),localText=bool(bridge.local_target),
                files=True,reminders=True,timeZones=clocks.available(),memory=True,desktopSources=desktop.exists(),
                desktopAssets=ready(location()),loopback="127.0.0.1")


def startup(home, credentials, budget=None):
    from .autonomy import MoriEngine
    from .model_gateway import Gateway
    return MoriEngine(home,TextBridge(),isolated=False,
                      gateway=Gateway(credentials,prefer_deepseek=True,budget=budget))


def ensure_version(db):
    if db.execute("PRAGMA user_version").fetchone()[0]>SCHEMA:
        raise ValueError("工作区由更高版本的 Relay 写入。已停止，请升级后再使用。")


def snapshot(source, destination, *, restore=False):
    """A restored copy is quarantined. Never replace or merge the active workspace."""
    src, dst=Path(source).expanduser(),Path(destination).expanduser()
    if not restore:
        src=src/"relay.sqlite3"
    if src.is_symlink() or dst.is_symlink():
        raise ValueError("请使用直接的备份路径，不能使用符号链接。")
    src, dst=src.resolve(),dst.resolve()
    if not src.is_file() or dst.exists() or dst.is_symlink():
        raise ValueError("请选择已有数据库和一个尚不存在的新目标。")
    if not dst.parent.is_dir():
        raise ValueError("目标的上级目录不存在。")
    with (src.parent/"service.lock").open("a") as lock:
        try:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError("请先停止此工作区的服务。") from None
        with closing(sqlite3.connect(src.as_uri()+"?mode=ro",uri=True)) as old:
            ensure_version(old)
            if not old.execute("SELECT 1 FROM sqlite_master WHERE name='inbox'").fetchone():
                raise ValueError("源文件不是 Relay 数据库。")
            if restore:
                dst.mkdir(mode=0o700)
                dst=dst/"relay.sqlite3"
                (dst.parent/"RESTORED-READ-ONLY").write_text("仅用于核对数据。请勿覆盖现用工作区。\n")
            dst.touch(mode=0o600,exist_ok=False)
            with closing(sqlite3.connect(dst)) as copy:
                old.backup(copy)
                if copy.execute("PRAGMA integrity_check").fetchall()!=[("ok",)] or copy.execute("PRAGMA foreign_key_check").fetchone():
                    raise ValueError("数据库备份校验失败，不可用于恢复。")
                copy.execute("PRAGMA journal_mode=DELETE")
                result={k:copy.execute("SELECT COUNT(*) FROM "+k).fetchone()[0]
                        for k in ("inbox","outbox","memory","tickets","follows")}
    return dict(file=str(dst),readOnly=restore,counts=result)


def service_config(home, port, mode, *, platform=None, user=None):
    platform=platform or sys.platform
    user=Path(user or Path.home())
    if platform not in ("linux","darwin") or not 1<=port<=65535 or mode not in ("basic","agent","desktop"):
        raise ValueError("用户服务要求 macOS 或 Linux 和固定本机端口。")
    home=Path(home).expanduser().resolve()
    service="org.relay.mori."+hashlib.sha256(str(home).encode()).hexdigest()[:12]
    cmd=[sys.executable,"-B","-m","relay","--home",str(home),"--port",str(port)]
    if mode!="basic":
        cmd+=["--"+mode]
    # No inherited cloud keys, shell, environment dump, or page grants.
    bins=[str(Path(tool).parent) for tool in (shutil.which(x) for x in
          ("node","python3","lark-cli","dsh","codex")) if tool and Path(tool).is_absolute()]
    env={"PATH":os.pathsep.join(dict.fromkeys(bins+["/opt/homebrew/bin","/usr/local/bin","/usr/bin","/bin","/usr/sbin","/sbin"]))}
    for name in ("RELAY_LOCAL_MODEL","RELAY_LOCAL_URL","RELAY_OLLAMA_MODEL","RELAY_DESKTOP_ASSETS"):
        if os.getenv(name):
            env[name]=os.environ[name]
    if "RELAY_LOCAL_URL" in env:
        # Block query strings, credentials and non-local endpoints before persisting configuration.
        TextBridge(env["RELAY_LOCAL_URL"],"service")
    for key in ("RELAY_LOCAL_MODEL","RELAY_OLLAMA_MODEL"):
        if key in env:
            value=env[key]
            if any(c in value for c in "@?#=&") or "://" in value:
                raise ValueError("启动配置仅接受模型名。")
            TextBridge(model=value)
    if any("\n" in s or "\r" in s or "\0" in s for s in cmd+[str(ROOT)]+list(env.values())):
        raise ValueError("请检查启动路径与本机配置。")
    if platform=="darwin":
        file=user/"Library"/"LaunchAgents"/(service+".plist")
        raw=plistlib.dumps(dict(Label=service,RunAtLoad=True,ProcessType="Background",
            ProgramArguments=cmd,WorkingDirectory=str(ROOT),EnvironmentVariables=env,
            KeepAlive={"SuccessfulExit":False},ThrottleInterval=30))
    else:
        file=user/".config"/"systemd"/"user"/(service+".service")
        raw=("\n".join(["[Unit]","Description=Relay personal assistant","[Service]","Type=simple",
            "WorkingDirectory="+str(ROOT).replace("%","%%"),
            "ExecStart="+" ".join(unit_arg(x) for x in cmd),
            *("Environment="+unit_arg(k+"="+v,environment=True) for k,v in env.items()),
            "UMask=0077","Restart=on-failure","RestartSec=30","[Install]",
            "WantedBy=default.target",""])).encode()
    return service,file,raw


def unit_arg(value, *, environment=False):
    # systemd expands specifiers everywhere, but expands $ only in ExecStart.
    value=value.replace("%","%%")
    return json.dumps(value if environment else value.replace("$","$$"),ensure_ascii=False)


def owned_service(path,service,home):
    if not path.is_file() or path.is_symlink() or path.stat().st_uid!=os.getuid():
        return False
    expected=str(Path(home).expanduser().resolve())
    try:
        if sys.platform=="darwin":
            data=plistlib.loads(path.read_bytes())
            cmd=data.get("ProgramArguments",[])
            return (data.get("Label")==service and isinstance(cmd,list)
                    and cmd[1:7]==["-B","-m","relay","--home",expected,"--port"])
        commands=[line for line in path.read_text().splitlines() if line.startswith("ExecStart=")]
        marker=" "+" ".join(unit_arg(a) for a in ("-B","-m","relay","--home",expected,"--port"))+" "
        return len(commands)==1 and marker in commands[0]
    except (ValueError,AttributeError,plistlib.InvalidFileException):
        return False


def service_action(action,home,port,mode):
    service,path,raw=service_config(home,port,mode)
    if action=="show":
        owned=owned_service(path,service,home)
        return dict(path=str(path),installed=owned,mode=mode,port=port,configured=owned and path.read_bytes()==raw)
    domain=f"gui/{os.getuid()}"
    def run(*args,absent=()):
        try:
            result=subprocess.run(args,timeout=35,capture_output=True)
        except (subprocess.SubprocessError,OSError):
            raise ValueError("系统未完成用户服务操作。请检查服务状态和本机权限。") from None
        if result.returncode and result.returncode not in absent:
            raise ValueError("系统未完成用户服务操作。请检查服务状态和本机权限，可在修复后用原参数重试。")
    if action=="install":
        if mode!="basic":
            preflight()
        if (Path(home)/"RESTORED-READ-ONLY").exists():
            raise ValueError("还原核对副本不能开启后台任务。")
        if mode=="desktop":
            from .desktop_bridge import check,location
            check(location(),models=False)
        if path.exists() or path.is_symlink():
            # Retain the exact file on timeout. Activation might have succeeded.
            if not owned_service(path,service,home) or path.read_bytes()!=raw:
                raise ValueError("已有其他用户服务配置。请先核对或卸载原配置。")
        else:
            path.parent.mkdir(parents=True,exist_ok=True)
            with path.open("xb") as f:
                os.fchmod(f.fileno(),0o600)
                f.write(raw)
        if sys.platform=="darwin":
            run("launchctl","bootstrap",domain,str(path))
        else:
            run("systemctl","--user","daemon-reload")
            run("systemctl","--user","enable","--now",path.name)
    elif action=="remove":
        if not owned_service(path,service,home):
            raise ValueError("未找到此工作区的用户服务配置。")
        if sys.platform=="darwin":
            # A registered file may never have loaded. A missing service is already stopped.
            run("launchctl","bootout",domain+"/"+service,absent=(3,113))
        else:
            run("systemctl","--user","disable","--now",path.name)
        path.unlink()
        if sys.platform=="linux":
            run("systemctl","--user","daemon-reload")
    else:
        raise ValueError("不支持的操作。")
    return dict(path=str(path),installed=path.exists())

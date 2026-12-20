import argparse
import json
import os
import sqlite3
from pathlib import Path

from . import admin
from .server import serve


def main():
    parser = argparse.ArgumentParser(description="Relay · Mori 本机助理")
    parser.add_argument("--port", type=int, default=int(os.getenv("RELAY_PORT", "8765")))
    parser.add_argument("--home", default=os.getenv("RELAY_HOME", str(Path.home()/".relay")))
    parser.add_argument("--open",action="store_true",help="打开本机网页")
    parser.add_argument("--credentials-home",type=Path,help="明确复用指定工作区已保存的 DeepSeek 密钥")
    mode=parser.add_mutually_exclusive_group()
    mode.add_argument("--agent",action="store_true",help="启用 Pi 文字助理")
    mode.add_argument("--desktop",action="store_true",help="启用 Pi 和选装的 Freefall 桌面桥")
    ops=parser.add_mutually_exclusive_group()
    ops.add_argument("--doctor",action="store_true",help="仅检查环境，不读取密钥、不发请求")
    ops.add_argument("--backup",type=Path,metavar="NEW_FILE",help="停机后备份本地数据库")
    ops.add_argument("--restore-from",type=Path,metavar="FILE",help="仅恢复到 --home 指定的新核对目录")
    ops.add_argument("--service",choices=["show","install","remove"],help="查看、安装或删除本用户的开机服务")
    args=parser.parse_args()
    os.umask(0o077)
    home=Path(args.home).expanduser().resolve()
    credentials=args.credentials_home.expanduser().resolve() if args.credentials_home else home
    kind="agent" if args.agent else "desktop" if args.desktop else "basic"
    if not 0<=args.port<=65535:
        parser.error("端口超出范围。")
    try:
        if args.doctor:
            result=admin.diagnosis(home,credentials)
        elif args.backup:
            result=admin.snapshot(home,args.backup)
        elif args.restore_from:
            result=admin.snapshot(args.restore_from,home,restore=True)
        elif args.service:
            if credentials!=home:
                parser.error("后台服务只使用自己的工作区。")
            result=admin.service_action(args.service,home,args.port,kind)
        else:
            if (home/"RESTORED-READ-ONLY").exists():
                parser.error("这是还原核对副本，不能启动后台任务。")
            if kind!="basic":
                admin.preflight()
            if args.desktop:
                if not args.port or args.open:
                    parser.error("桌面版需要明确的本机端口和手动打开入口。")
                bridge=Path(__file__).resolve().parent/"desktop_bridge"/"start.mjs"
                if not bridge.is_file():
                    parser.error("请先安装桌面桥，或使用 --agent 启动文字版。")
                from .desktop_bridge import location,check
                assets=location()
                check(assets,models=False)  # Node verifies both weights before spawning any workers.
                os.environ.update(RELAY_DESKTOP_ASSETS=str(assets),RELAY_HOME=str(home),RELAY_PORT=str(args.port),
                                  RELAY_CREDENTIALS_HOME=str(credentials))
                os.execvp("node",["node",str(bridge)])
            serve(home,args.port,args.open,agent=args.agent,credentials=credentials)
            return
        print(json.dumps(result,ensure_ascii=False,indent=2))
    except (ValueError,OSError,sqlite3.Error) as exc:
        parser.error(str(exc))


if __name__=="__main__":
    main()

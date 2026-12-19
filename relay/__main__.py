import argparse
import os
from pathlib import Path

from .server import serve


def main():
    parser = argparse.ArgumentParser(description="Relay · Mori 本机助理")
    parser.add_argument("--port", type=int, default=int(os.getenv("RELAY_PORT", "8765")))
    parser.add_argument("--home", default=os.getenv("RELAY_HOME", str(Path.home() / ".relay")))
    parser.add_argument("--open", action="store_true", help="启动后打开默认浏览器；已有实例则回到它")
    parser.add_argument("--desktop", action="store_true", help="启用本机 Mori 与 Freefall 桌面桥")
    args = parser.parse_args()
    if args.desktop:
        bridge = Path(__file__).resolve().parents[2]/"super-agent/scripts/probe/freefall-vision.mjs"
        if not bridge.is_file() or not 1 <= args.port <= 65535 or args.open:
            parser.error("桌面模式需要相邻的 super-agent、本机端口和手动打开入口。")
        from .pi_runtime import preflight
        try:
            preflight()
        except ValueError as exc:
            parser.error(str(exc))
        os.environ.update(RELAY_HOME=str(Path(args.home).expanduser().resolve()), RELAY_PORT=str(args.port))
        os.execvp("node", ["node", str(bridge), "--gateway", "--personal"])
    serve(args.home, args.port, args.open)


if __name__ == "__main__":
    main()

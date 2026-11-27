import argparse
import os
from pathlib import Path

from .server import serve


def main():
    parser = argparse.ArgumentParser(description="Relay · Mori 本机助理")
    parser.add_argument("--port", type=int, default=int(os.getenv("RELAY_PORT", "8765")))
    parser.add_argument("--home", default=os.getenv("RELAY_HOME", str(Path.home() / ".relay")))
    parser.add_argument("--open", action="store_true", help="启动后打开默认浏览器；已有实例则回到它")
    args = parser.parse_args()
    serve(args.home, args.port, args.open)


if __name__ == "__main__":
    main()

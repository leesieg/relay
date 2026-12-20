"""Install or verify the optional scoped desktop bridge."""
import argparse
import json
import os
import subprocess
from pathlib import Path

from . import install, check, location


def main():
    p=argparse.ArgumentParser(description="安装或校验可选桌面组件，不修改系统隐私授权。")
    p.add_argument("--install",action="store_true",help="仅安装到新目录，默认只校验。")
    p.add_argument("--assets",type=Path)
    p.add_argument("--cache",type=Path,help="可选的已下载模型和源码缓存")
    p.add_argument("--offline",action="store_true",help="只读本机缓存")
    a=p.parse_args()
    os.umask(0o077)
    root=location(a.assets)
    try:
        result=install(root,a.cache and a.cache.expanduser().resolve(),a.offline) if a.install else check(root)
    except (ValueError,OSError,subprocess.SubprocessError) as e:
        p.error(str(e))
    print(json.dumps(result,ensure_ascii=False))


if __name__=="__main__":
    main()

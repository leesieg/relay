"""Opt-in macOS verification. A fresh copy gets only project sources and locked package caches."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT=Path(__file__).resolve().parents[1]


def main():
    p=argparse.ArgumentParser(description="离线安装可选组件。默认不访问任何窗口、账户和模型 API。")
    p.add_argument("--cache",required=True,type=Path)
    p.add_argument("--phone-local",action="store_true",help="在临时工作区验证本机配对")
    p.add_argument("--pdf-local",action="store_true",help="仅在已获准时验证新建测试 PDF 和文本编辑文档")
    p.add_argument("--calculator-and-test-editor",action="store_true")
    p.add_argument("--approve-deepseek",action="store_true")
    p.add_argument("--credentials-home",type=Path)
    p.add_argument("--ledger",type=Path)
    p.add_argument("--cap-micro-cny",type=int)
    args=p.parse_args()
    if args.approve_deepseek and not (args.calculator_and_test_editor and args.credentials_home and
                                       args.ledger and args.cap_micro_cny and args.cap_micro_cny>0):
        p.error("Cloud test requires a scoped calculator task, credentials reference and shared budget")
    if not __debug__ or sys.platform!="darwin":
        p.error("Run on macOS with assertions enabled.")
    cache=args.cache.resolve(strict=True)
    uv=subprocess.check_output(["uv","cache","dir"],text=True).strip()
    with tempfile.TemporaryDirectory(prefix="Relay 独立安装 ") as tmp:
        name=Path(tmp).resolve()
        root=name/"Mori App"
        for folder in ("relay","tests"):
            shutil.copytree(ROOT/folder,root/folder,ignore=shutil.ignore_patterns("__pycache__","node_modules",".*"))
        env={"HOME":str(name),"PATH":os.environ["PATH"],"LANG":"en_US.UTF-8","UV_CACHE_DIR":uv,
             "PYTHONPATH":".","PYTHONUNBUFFERED":"1","TMPDIR":str(name)}
        def run(*argv,timeout=400):
            subprocess.run(argv,cwd=root,env=env,stdin=-3,check=True,timeout=timeout)
        run("npm","ci","--prefix","relay/pi","--offline","--ignore-scripts","--no-audit","--no-fund",
            "--cache",str(Path.home()/".npm"))
        cli=[sys.executable,"-B","-m","relay.desktop_bridge"]
        run(*cli,"--install","--cache",cache,"--offline",timeout=1600)
        run(*cli)
        assert (root/".relay/desktop/relay-assets.json").is_file()
        print("Fresh desktop · hashes and signatures verified")
        # Let the test runner resolve only its own temporary home unless an explicit
        # credential reference and the corresponding single-window scope were given.
        test=[sys.executable,"-B","tests/check_desktop.py"]
        if args.phone_local:
            run(*test,"--phone-local")
        if args.calculator_and_test_editor:
            paid=(["--deepseek","--ledger",args.ledger.resolve(),"--cap-micro-cny",str(args.cap_micro_cny),
                   "--credentials-home",args.credentials_home.resolve()] if args.approve_deepseek else [])
            run(*test,"--calculator-and-test-editor",*paid)
        if args.pdf_local:
            run(*test,"--pdf-local")
    assert not name.exists()
    print("Fresh desktop · temporary installation removed")


if __name__=="__main__":
    main()

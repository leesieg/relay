"""Reproducible optional macOS component, separate from personal records."""
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE=Path(__file__).resolve().parent
BRIDGE_VERSION="1.0.0"
REVISION="df37774d3d7c7da9dc87eb2af8f74bdb2ba6e594"
REPO="https://modelscope.cn/models/Qwen/Qwen3-VL-2B-Instruct-GGUF/resolve/1d49f1a70c0c1ea52f82fd46ea44b388183aa16c/"
WEIGHTS="Qwen3VL-2B-Instruct-Q8_0.gguf"
FILES={
    "freefall.tar.gz":("https://codeload.github.com/walidboulanouar/freefall/tar.gz/"+REVISION,
                       "48c5de06454b4a0f72a7cdc6b1e6188a0cdddf697ce0b975e6f86a6104dfeecd"),
    "llama-b13373.tar.gz":("https://github.com/ggml-org/llama.cpp/releases/download/b13373/llama-b13373-bin-macos-arm64.tar.gz",
                           "0791281e1631eda5a27f6ee864ed05a8ae0054629e354d25465a200816d9e410"),
    WEIGHTS:(REPO+WEIGHTS,"1e8db19207c8ce0733ddd78c2eff8a9e22c27c82f4443df94c25792ed8fe04f2"),
    "mmproj-"+WEIGHTS:(REPO+"mmproj-"+WEIGHTS,"f9a68fabba69c3b81e153367b2c7521030b0fa8bb0de400c9599c8e6725f9c82")
}
HELPERS=["relay-planner","relay-windows","relay-preview"]


def location(raw=None):
    return Path(raw or os.getenv("RELAY_DESKTOP_ASSETS") or HERE.parents[1]/".relay/desktop").expanduser().resolve()


def digest(path):
    h=hashlib.sha256()
    with Path(path).open("rb") as f:
        for chunk in iter(lambda:f.read(4<<20),b""):
            h.update(chunk)
    return h.hexdigest()


def signature(path):
    try:
        subprocess.run(["/usr/bin/codesign","--verify","--strict",str(path)],check=True,capture_output=True,timeout=15)
    except (OSError,subprocess.SubprocessError):
        raise ValueError("本机代码签名校验失败 · "+path.name) from None


def supported():
    arm=sys.platform=="darwin" and (platform.machine()=="arm64" or
        subprocess.run(["/usr/sbin/sysctl","-n","hw.optional.arm64"],capture_output=True).stdout.strip()==b"1")
    if not arm or int(platform.mac_ver()[0].split(".")[0])<14:
        raise ValueError("桌面扩展需要 macOS 14 以上的 Apple Silicon 设备。请使用 --agent 运行文字版。")


def manifest(root):
    paths=[root/"swift-out"/n for n in HELPERS]+[root/"llama/llama-server",root/"requirements.txt"]
    paths+=sorted((root/"llama").glob("*.dylib"))
    paths+=sorted((root/"source/src/freefall").rglob("*.py"))
    return dict(version=BRIDGE_VERSION,freefall=REVISION,
                files={str(p.relative_to(root)):digest(p) for p in paths},
                build={p.name:digest(p) for p in [*HERE.glob("*.mjs"),*HERE.glob("*.swift")]})


def ready(root):
    return (root/"relay-assets.json").is_file() and (root/".venv/bin/python").is_file() and all(
        (root/"swift-out"/n).is_file() for n in HELPERS)


def check(root,*,models=True):
    supported()
    if not ready(root):
        raise ValueError("缺少桌面组件。运行 python3 -m relay.desktop_bridge --install 或改用 --agent。")
    if root.stat().st_uid!=os.getuid() or root.stat().st_mode & 0o022:
        raise ValueError("请使用本人独占可写的桌面组件目录。")
    if json.loads((root/"relay-assets.json").read_text())!=manifest(root):
        raise ValueError("桌面组件内容或版本有变，请在新目录重新安装并核对。")
    if models:
        for name in (WEIGHTS,"mmproj-"+WEIGHTS):
            if digest(root/name)!=FILES[name][1]:
                raise ValueError("模型摘要不匹配 · "+name)
    for path in [root/"swift-out"/n for n in HELPERS]+[root/"llama/llama-server"]:
        signature(path)
    return dict(version=BRIDGE_VERSION,assets=str(root),freefall=REVISION,models=models,
                signatures="verified",helpers=HELPERS)


LOCK=r"""
from pathlib import Path
import re,tomllib
s=Path("source")
deps={d.lower() for d in tomllib.loads((s/"pyproject.toml").read_text())["project"]["dependencies"]
      if "sys_platform" not in d}
parts=re.split(r"(?m)(?=^[a-zA-Z0-9_-]+==)",(s/"scripts/brain-lock.txt").read_text())
entries=[p for p in parts if p and p.split()[0].lower() in deps]
if len(entries)!=len(deps) or len(deps)!=34: raise ValueError("unexpected dependency set")
Path("requirements.txt").write_text("".join(entries))
"""


def install(root,cache=None,offline=False):
    supported()
    if root.exists() or root.is_symlink():
        raise ValueError("请选择空缺的安装路径。安装不会覆盖现有版本。")
    for binary in ("node","uv","python3.12","swiftc","xcrun"):
        if not shutil.which(binary):
            raise ValueError("缺少 "+binary)
    if offline and not cache:
        raise ValueError("离线安装需要 --cache 指向四个固定版本文件所在目录。")
    root.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    # Keep the final venv path stable. A failed installation remains resumable by
    # choosing a fresh directory. Existing runtime files are never overwritten.
    root.mkdir(mode=0o700)
    env={k:v for k,v in os.environ.items() if k in ("HOME","LANG","PATH","TMPDIR","UV_CACHE_DIR")}
    def run(*args):
        subprocess.run(args,cwd=root,env=env,check=True,timeout=1500,stdin=subprocess.DEVNULL)
    with tempfile.TemporaryDirectory(dir=root) as temporary:
        for name,(url,expected) in FILES.items():
            path=(Path(temporary) if name.endswith(".gz") else root)/name
            if cache and (cache/name).is_file():
                shutil.copyfile(cache/name,path)
            elif offline:
                raise ValueError("缓存缺少 "+name)
            else:
                run("/usr/bin/curl","--proto","=https","--proto-redir","=https","-fLsS","--retry","2","-o",path,url)
            if digest(path)!=expected:
                raise ValueError("资源摘要不匹配 · "+name)
            if name.endswith(".gz"):
                out=root/("source" if name.startswith("freefall") else "llama")
                out.mkdir()
                run("/usr/bin/tar","-xzf",path,"-C",out,"--strip-components=1")
    py=root/".venv/bin/python"
    uv=["uv","--offline"] if offline else ["uv"]
    run(*uv,"venv","--python",shutil.which("python3.12"),"--no-python-downloads",root/".venv")
    run(py,"-B","-c",LOCK)
    run(*uv,"pip","install","--python",py,"--only-binary",":all:","--require-hashes","--no-deps","-r","requirements.txt")
    env["RELAY_DESKTOP_ASSETS"]=str(root)
    # The Swift driver can trap before emitting a diagnostic when TMPDIR is
    # too long for its local socket. Never shorten or relocate the user's install.
    with tempfile.TemporaryDirectory(prefix="relay-build-",dir="/private/tmp") as short:
        env["TMPDIR"]=short
        run("node",HERE/"start.mjs","--build")
    env.pop("TMPDIR",None)
    run("node",HERE.parents[1]/"tests/check_planner.mjs")
    (root/"relay-assets.json").write_text(json.dumps(manifest(root),sort_keys=True))
    return check(root)

"""Read a single explicitly chosen PDF locally. No screenshots and no cloud."""
import hashlib
import json
import os
import stat
import subprocess
import time
from pathlib import Path

from .desktop_bridge import location, signature, supported
from .continuity import SECRET

LIMIT=25*1024*1024
ERRORS={
    "locked":"桌面已锁定或当前不可用，请解锁后重新发起。",
    "permission":"定位页面需要辅助功能权限。没有录制屏幕。",
    "document":"无法核对原 PDF，可能已变动、加密、受保护或过大。",
    "target":"预览没有打开选定的 PDF。请确认文档和窗口可用。",
    "stale":"窗口或文件已变化，停止定位。",
    "takeover":"检测到用户接管，未继续操作。",
    "miss":"文档中未找到该段可检索文字。图片和扫描件不会自动识别。",
    "ambiguous":"多页包含这个短语，请补充更具体的查找内容。",
    "unverified":"已查找文件，但无法确认预览所在页。请在预览里核对。"
}


def snapshot(path):
    try:
        with os.fdopen(os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK),"rb") as f:
            st=os.fstat(f.fileno())
            if (not stat.S_ISREG(st.st_mode) or st.st_nlink!=1 or st.st_uid!=os.getuid()
                    or not 5<st.st_size<=LIMIT or f.read(5)!=b"%PDF-"):
                raise ValueError(ERRORS["document"])
            f.seek(0)
            sha=hashlib.sha256(f.read(LIMIT+1)).hexdigest()
            current=path.stat()
            if (not os.path.samestat(st,current) or current.st_mtime_ns!=st.st_mtime_ns
                    or path.resolve(strict=True)!=path):
                raise ValueError(ERRORS["document"])
    except (OSError,RuntimeError):
        raise ValueError(ERRORS["document"]) from None
    return dict(path=str(path),device=st.st_dev,inode=st.st_ino,modified=st.st_mtime_ns,sha256=sha)


def select(raw):
    if not isinstance(raw,str) or len(raw)>2048 or any(x in raw for x in "\0\r\n"):
        raise ValueError("请指定本机 PDF 路径。")
    path=Path(raw).expanduser()
    if (not path.is_absolute() or path.suffix.lower()!=".pdf" or path.is_symlink()
            or any(t.startswith(".") for t in path.parts)):
        raise ValueError("只允许选择可见目录中的单个 PDF 文件。")
    return snapshot(path.resolve())


def find(scope,query,task,check):
    supported()
    if (not isinstance(query,str) or not 1<=len(query.strip())<=72 or query.strip().casefold() not in task.casefold()
            or SECRET.search(query) or any(x in query for x in "\r\n\0")):
        raise ValueError("请在问题中明确指定 PDF 中的查找短语。")
    def verify():
        check()
        if any(scope.get(k)!=v for k,v in snapshot(Path(scope["path"])).items()):
            raise ValueError(ERRORS["document"])
    helper=location()/"swift-out/relay-preview"
    signature(helper)
    payload=json.dumps(dict(path=scope["path"],sha=scope["sha256"],query=query.strip())).encode()
    verify()
    deadline=time.monotonic()+25
    try:
        with subprocess.Popen([str(helper)],stdin=-1,stdout=-1,stderr=subprocess.DEVNULL,
                              env={"PATH":"/usr/bin:/bin","LANG":"en_US.UTF-8"}) as p:
            try:
                while time.monotonic()<deadline:
                    check()
                    try:
                        raw=p.communicate(payload,timeout=.15)[0]
                        break
                    except subprocess.TimeoutExpired:
                        payload=None
                else:
                    raise ValueError(ERRORS["unverified"])
            finally:
                if p.poll() is None:
                    p.kill()
                    p.wait()
            result=json.loads(raw)
    except (OSError,subprocess.SubprocessError,json.JSONDecodeError):
        raise ValueError(ERRORS["unverified"]) from None
    verify()
    if result.get("error"):
        raise ValueError(ERRORS.get(result["error"],ERRORS["unverified"]))
    page,count,excerpt=result.get("page"),result.get("count"),result.get("excerpt")
    if (result.get("sha")!=scope["sha256"] or result.get("displayed")!=page or type(page) is not int
            or type(count) is not int or not 1<=page<=count<=250 or not isinstance(excerpt,str)
            or len(excerpt)>640 or query.strip().casefold() not in excerpt.casefold()):
        raise ValueError(ERRORS["unverified"])
    return f"预览 · {Path(scope['path']).name} · 第 {page}/{count} 页\n{excerpt}"

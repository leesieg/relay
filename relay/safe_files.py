"""One explicitly chosen directory, one version-bound plain text file per call."""
import fcntl
import hashlib
import os
import re
import stat
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

from .continuity import SECRET

MAX_BYTES=64*1024
SAFE=re.compile(r"[^./\\\0\r\n][^/\\\0\r\n]{0,129}\.(?:txt|md|csv)",re.I)


def root_spec(raw):
    if not isinstance(raw,str) or not 0<len(raw)<2048:
        raise ValueError("请指定一个本机文件夹。")
    path=Path(raw).expanduser()
    if not path.is_absolute() or ".." in path.parts or path==Path("/"):
        raise ValueError("请选择专用文件夹，不能选系统根目录。")
    canonical=path.resolve(strict=True)
    if canonical==Path.home().resolve() or any(p.startswith(".") for p in canonical.parts):
        raise ValueError("请选择可见的专用目录，不能使用整个主目录或隐藏目录。")
    if path.is_symlink():
        raise ValueError("不能选择符号链接。")
    st=canonical.stat()
    if not stat.S_ISDIR(st.st_mode) or st.st_uid!=os.getuid():
        raise ValueError("请选择当前用户拥有的文件夹。")
    return dict(path=str(canonical),device=st.st_dev,inode=st.st_ino)


@contextmanager
def directory(scope):
    fd=os.open("/",os.O_RDONLY|os.O_DIRECTORY)
    try:
        for part in Path(scope["path"]).parts[1:]:
            if part in ("..","."):
                raise ValueError("目录无效。")
            nxt=os.open(part,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW,dir_fd=fd)
            os.close(fd)
            fd=nxt
        st=os.fstat(fd)
        if (st.st_dev,st.st_ino)!=(scope["device"],scope["inode"]) or st.st_uid!=os.getuid():
            raise ValueError("目标文件夹已变化，请重新选择。")
        yield fd
    finally:
        os.close(fd)


def filename(name):
    if (not isinstance(name,str) or not SAFE.fullmatch(name) or name.strip()!=name
            or len(name.encode())>230 or any(ord(c)<32 or 0x202a<=ord(c)<=0x202e or 0x2066<=ord(c)<=0x2069 for c in name)):
        raise ValueError("仅支持目录内的一层 .txt、.md 或 .csv 普通文件。")
    return name


def inspect_at(fd,name):
    try:
        info=os.stat(name,dir_fd=fd,follow_symlinks=False)
    except FileNotFoundError:
        return None,""
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink!=1 or info.st_uid!=os.getuid() or
            info.st_size>MAX_BYTES):
        raise ValueError("拒绝链接、特殊文件、其他用户的文件或超过 64 KB 的文件。")
    handle=os.open(name,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK,dir_fd=fd)
    with os.fdopen(handle,"rb") as f:
        after=os.fstat(handle)
        if not os.path.samestat(info,after) or after.st_nlink!=1 or not stat.S_ISREG(after.st_mode):
            raise ValueError("目标已切换。")
        raw=f.read(MAX_BYTES+1)
        end=os.fstat(handle)
    if len(raw)>MAX_BYTES or info.st_ctime_ns!=end.st_ctime_ns or end.st_size!=len(raw) or b"\x00" in raw:
        raise ValueError("请使用稳定的 UTF-8 文本文件。")
    try:
        text=raw.decode("utf-8")
    except UnicodeError:
        raise ValueError("仅支持 UTF-8 文本。") from None
    return [info.st_dev,info.st_ino,info.st_ctime_ns,hashlib.sha256(raw).hexdigest()],text


def inspect(scope,name):
    with directory(scope) as fd:
        return inspect_at(fd,filename(name))


class MissingFile(ValueError):
    pass


def read(scope,name):
    version,body=inspect(scope,name)
    if not version:
        raise MissingFile("未找到指定文件。")
    if SECRET.search(body):
        raise ValueError("内容可能包含凭据。请先在本机筛除敏感信息。")
    return version,body


def save(scope,name,expected,content,check):
    filename(name)
    raw=content.encode("utf-8")
    if not raw or len(raw)>MAX_BYTES or b"\0" in raw:
        raise ValueError("写入内容为空或超过 64 KB。")
    with directory(scope) as fd:
        fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        temp=".relay-"+uuid4().hex
        tmpfd=os.open(temp,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,mode=0o600,dir_fd=fd)
        try:
            with os.fdopen(tmpfd,"wb") as f:
                f.write(raw)
                f.flush()
                os.fsync(f.fileno())
            check()
            with directory(scope):
                current,_=inspect_at(fd,name)
                if current!=expected:
                    raise ValueError("文件版本已改变，请重新预览。")
                if current is None:
                    # Hard-link the staged content into a vacant name, atomically, without clobbering.
                    os.link(temp,name,src_dir_fd=fd,dst_dir_fd=fd,follow_symlinks=False)
                    os.unlink(temp,dir_fd=fd)
                else:
                    os.replace(temp,name,src_dir_fd=fd,dst_dir_fd=fd)
                actual,body=inspect_at(fd,name)
                if not actual or body!=content or actual[-1]!=hashlib.sha256(raw).hexdigest():
                    raise ValueError("写入后未能读回相同内容，请检查目标。")
                return actual
        finally:
            try:
                os.unlink(temp,dir_fd=fd)
            except FileNotFoundError:
                pass

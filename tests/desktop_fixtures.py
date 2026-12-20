"""Disposable two-page fixture and cleanup limited to the newly opened test windows."""
import os
import re
import subprocess
import tempfile
from pathlib import Path

from relay.desktop_bridge import location


def sample_pdf(path):
    assert path.name=="Relay-sample.pdf" and not path.exists()
    data=[b"<< /Type /Catalog /Pages 2 0 R >>",b"<< /Type /Pages /Kids [3 0 R 4 0 R] /Count 2 >>"]
    data += [f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 5 0 R >> >> /Contents {i} 0 R >>".encode() for i in (6,7)]
    data.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    for title in ["Meeting - Arrival 8:20","BUDGET - Stay 360 + Travel 90 = 450 CNY"]:
        content=f"BT /F1 17 Tf 64 650 Td ({title}) Tj ET".encode()
        data.append(f"<< /Length {len(content)} >>\nstream\n".encode()+content+b"\nendstream")
    blob=b"%PDF-1.4\n"
    offsets=[b"0000000000 65535 f \n"]
    for i,obj in enumerate(data,1):
        offsets.append(f"{len(blob):010d} 00000 n \n".encode())
        blob+=f"{i} 0 obj\n".encode()+obj+b"\nendobj\n"
    end=len(blob)
    blob+=f"xref\n0 {len(data)+1}\n".encode()+b"".join(offsets)
    blob+=f"trailer << /Size {len(data)+1} /Root 1 0 R >>\nstartxref\n{end}\n%%EOF\n".encode()
    path.write_bytes(blob)
    path.chmod(0o400)


def running(name):
    if name not in ("Preview","Calculator","TextEdit"):
        raise ValueError
    r=subprocess.run(["/usr/bin/pgrep","-x",name],capture_output=True,text=True)
    if r.returncode not in (0,1) or r.stderr:
        raise RuntimeError("cannot identify owned test windows")
    return {int(pid) for pid in r.stdout.split()}


CLOSE=r"""
import AppKit
import ApplicationServices
let args=CommandLine.arguments
let pid=Int32(args[1])!
let name=args[2]
let path=args[3]
let names=["Calculator":"com.apple.calculator","TextEdit":"com.apple.TextEdit","Preview":"com.apple.Preview"]
guard let app=NSRunningApplication(processIdentifier:pid),app.bundleIdentifier==names[name],
      app.bundleURL?.path=="/System/Applications/"+name+".app" else {exit(2)}
let ax=AXUIElementCreateApplication(pid)
func attr(_ a:AXUIElement,_ k:String)->CFTypeRef?{
    var value:CFTypeRef?
    guard AXUIElementCopyAttributeValue(a,k as CFString,&value) == .success else {return nil}
    return value
}
guard let all=attr(ax,kAXWindowsAttribute) as? [AXUIElement] else {exit(3)}
let windows=all.filter{attr($0,kAXSubroleAttribute) as? String == "AXStandardWindow"}
guard windows.count==1 else {exit(4)}
let w=windows[0]
if name=="Calculator" {
    guard path=="-" else {exit(5)}
} else {
    guard let raw=attr(w,kAXDocumentAttribute) as? String,let url=URL(string:raw),
          url.isFileURL,url.resolvingSymlinksInPath().path==URL(fileURLWithPath:path).resolvingSymlinksInPath().path else {exit(6)}
}
guard attr(w,"AXEdited") as? Bool != true else {exit(7)}
guard app.terminate() else {exit(8)}
let end=Date(timeIntervalSinceNow:4)
while !app.isTerminated && Date()<end {RunLoop.current.run(until:Date(timeIntervalSinceNow:0.05))}
if !app.isTerminated {exit(9)}
"""


def close_new(before,name,path=None,*,pid=None):
    if path:
        assert name=="Preview" and path.name=="Relay-sample.pdf" or (
              name=="TextEdit" and re.fullmatch(r"Relay-[0-9a-f]{16}\.rtf",path.name) and path.parent.name.startswith("v-"))
        assert str(path.resolve()).startswith("/private/") and "Relay-verify-" in str(path)
    else:
        assert name=="Calculator" and not before and pid
    matches=running(name)-before
    if not matches:
        return
    if pid is not None:
        assert matches=={pid}
    assert len(matches)==1
    with tempfile.TemporaryDirectory(prefix="relay-stop-",dir="/private/tmp") as tmp:
        swift=Path(tmp)/"close.swift"
        exe=Path(tmp)/"close"
        swift.write_text(CLOSE)
        root=location()
        args=["swiftc","-swift-version","5","-target","arm64-apple-macosx14.0",
              "-module-cache-path",str(root/"clang-cache")]
        if (root/"overlay.json").exists():
            args+=["-vfsoverlay",str(root/"overlay.json"),"-Xcc","-ivfsoverlay","-Xcc",str(root/"overlay.json")]
        subprocess.run([*args,str(swift),"-o",str(exe)],check=True,timeout=60,
                       env={"PATH":os.environ["PATH"],"HOME":tmp,"TMPDIR":tmp,"LANG":"en_US.UTF-8"})
        subprocess.run([str(exe),str(matches.pop()),name,str(path.resolve()) if path else "-"],
                       check=True,timeout=10,env={"PATH":"/usr/bin:/bin"})
    assert not (running(name)-before)

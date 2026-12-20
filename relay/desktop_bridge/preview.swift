// Scoped macOS Preview adapter. No key events, display capture, editing or arbitrary menu actions.
import AppKit
import PDFKit
import CryptoKit
import FreefallClient

typealias Object = [String:Any]
let parent = getppid()
let began = ProcessInfo.processInfo.systemUptime
func finish(_ body:Object) -> Never {
    FileHandle.standardOutput.write(try! JSONSerialization.data(withJSONObject:body))
    exit(0)
}
func fail(_ key:String) -> Never {finish(["error":key])}
func checkInput() {
    guard relayDesktopActive() else { fail("locked") }
    guard AXIsProcessTrusted() else {fail("permission")}
    let elapsed = ProcessInfo.processInfo.systemUptime - began
    guard getppid()==parent, parent>1, elapsed<24 else {fail("stale")}
    for type in [CGEventType.leftMouseDown,.rightMouseDown,.keyDown,.leftMouseDragged,.scrollWheel] {
        if CGEventSource.secondsSinceLastEventType(.hidSystemState,eventType:type)<elapsed {fail("takeover")}
    }
}
func wait<T>(_ seconds:Double, _ condition:()->T?) -> T? {
    let end = ProcessInfo.processInfo.systemUptime + seconds
    repeat {
        checkInput()
        if let result=condition() {return result}
        RunLoop.current.run(until:Date(timeIntervalSinceNow:0.06))
    } while ProcessInfo.processInfo.systemUptime<end
    return nil
}
func canonicalPath(_ url:URL)->String? {
    guard let buf=realpath(url.path,nil) else {return nil}
    defer {free(buf)}
    return String(cString:buf)
}
func owned(_ url:URL,_ sha:String) -> Data {
    guard canonicalPath(url)==url.path,
          let a=try? FileManager.default.attributesOfItem(atPath:url.path),
          a[.type] as? FileAttributeType == .typeRegular, a[.referenceCount] as? Int == 1,
          (a[.size] as? Int ?? Int.max)<=25*1024*1024,
          let bytes=try? Data(contentsOf:url),
          SHA256.hash(data:bytes).map({ String(format:"%02x",$0) }).joined()==sha else {fail("document")}
    return bytes
}
func target(_ root:AXNode,_ url:URL) -> AXNode? {
    guard let raw=root.attr(kAXFocusedWindowAttribute),CFGetTypeID(raw)==AXUIElementGetTypeID() else {return nil}
    let w=AXNode(raw as! AXUIElement)
    guard w.role=="AXWindow",w.pid==root.pid,let doc=w.string(kAXDocumentAttribute),
          let file=URL(string:doc),file.isFileURL,canonicalPath(file)==url.path else {return nil}
    return w
}
func current(_ w:AXNode,_ url:URL,_ count:Int) -> Int? {
    if count==1 {return 1}
    let names=[url.lastPathComponent,url.deletingPathExtension().lastPathComponent]
    var values=[w.title,w.label,w.string("AXSubtitle") ?? ""]
    if let bar=w.children.first(where:{$0.role=="AXToolbar"}) {
        for item in bar.children {
            values += [item.label,item.title,item.value ?? ""]
            for sub in item.children where ["AXStaticText","AXTextField","AXGroup"].contains(sub.role) {
                values += [sub.label,sub.value ?? "",sub.title]
            }
        }
    }
    let patterns=[#"(?i)\bpage\s*(\d+)\s*(?:of|/)\s*"#, #"(?:第\s*)?(\d+)\s*[页頁]?\s*[（(，,/· ]*\s*(?:共|/)\s*"#]
    for raw in values where !raw.isEmpty {
        let text=names.reduce(raw){$0.replacingOccurrences(of:$1,with:"")}
        for start in patterns {
            let exp=try! NSRegularExpression(pattern:start+String(count)+#"(?!\d)"#)
            if let match=exp.firstMatch(in:text,range:NSRange(text.startIndex...,in:text)),
               let r=Range(match.range(at:1),in:text),let n=Int(text[r]),(1...count).contains(n) {return n}
        }
    }
    return nil
}
func move(_ root:AXNode,_ w:AXNode,_ url:URL,_ count:Int,_ page:Int,_ app:NSRunningApplication) {
    func verify(){
        checkInput()
        guard app.isActive,!app.isTerminated,let now=target(root,url),CFEqual(w.element,now.element),
              !(w.attr(kAXMinimizedAttribute) as? Bool ?? true) else {fail("stale")}
    }
    verify()
    guard let raw=root.attr(kAXMenuBarAttribute),CFGetTypeID(raw)==AXUIElementGetTypeID() else {fail("target")}
    let bar=AXNode(raw as! AXUIElement)
    guard let at=wait(2,{ current(w,url,count) }) else {fail("unverified")}
    if at != page {
        let choices=["Go to Page…","Go to Page...","前往页面…","前往頁面…","跳至页面…"]
        guard let menu=bar.first(maxNodes:900,where:{
            $0.pid==root.pid && $0.role=="AXMenuItem" && choices.contains($0.title)
        }),menu.enabled else {fail("unverified")}
        verify()
        guard menu.perform(kAXPressAction),
              let sheet=wait(2,{w.children.first(where:{$0.role=="AXSheet" && $0.pid==root.pid})}) else {fail("unverified")}
        func ownsSheet()->Bool {
            checkInput()
            guard app.isActive,!app.isTerminated,let focus=root.attr(kAXFocusedWindowAttribute),
                  CFEqual(focus,sheet.element),w.children.contains(where:{CFEqual($0.element,sheet.element)}),
                  let raw=w.string(kAXDocumentAttribute),let file=URL(string:raw),file.isFileURL,
                  canonicalPath(file)==url.path else {return false}
            return true
        }
        let fields=sheet.children.filter{$0.role=="AXTextField" && !$0.isSecure && $0.pid==root.pid}
        guard ownsSheet(),fields.count==1,let field=fields.first,field.enabled,
              field.set(kAXValueAttribute,String(page) as CFString),field.value==String(page),
              let button=sheet.attr(kAXDefaultButtonAttribute),CFGetTypeID(button)==AXUIElementGetTypeID(),
              ownsSheet() else {fail("stale")}
        let confirm=AXNode(button as! AXUIElement)
        guard confirm.role=="AXButton",confirm.pid==root.pid,confirm.enabled,confirm.perform(kAXPressAction),
              wait(3,{()->Bool? in
                  guard app.isActive,let now=target(root,url),CFEqual(w.element,now.element) else {return nil}
                  return current(w,url,count)==page ? true:nil
              }) == true else {fail("unverified")}
    }
    verify()
    guard current(w,url,count)==page else {fail("unverified")}
}

@main struct Locate {
    static func main(){
        guard relayDesktopActive() else { fail("locked") }
        _=NSApplication.shared
        guard let d=try? JSONSerialization.jsonObject(with:FileHandle.standardInput.readDataToEndOfFile()) as? [String:String],
              let path=d["path"],let sha=d["sha"],let query=d["query"],!query.isEmpty,query.count<=72 else {fail("document")}
        let url=URL(fileURLWithPath:path)
        guard url.pathExtension.lowercased()=="pdf",let pdf=PDFDocument(data:owned(url,sha)),
              !pdf.isLocked,pdf.allowsCopying,(1...250).contains(pdf.pageCount) else {fail("document")}
        var hit:Int?
        var excerpt=""
        for i in 0..<pdf.pageCount {
            if let text=pdf.page(at:i)?.string,let r=text.range(of:query,options:.caseInsensitive) {
                if hit != nil {fail("ambiguous")}
                hit=i+1
                let a=text.index(r.lowerBound,offsetBy:-180,limitedBy:text.startIndex) ?? text.startIndex
                let b=text.index(r.upperBound,offsetBy:320,limitedBy:text.endIndex) ?? text.endIndex
                excerpt=String(text[a..<b]).trimmingCharacters(in:.whitespacesAndNewlines)
            }
        }
        guard let page=hit else {fail("miss")}
        checkInput()
        let bundle="com.apple.Preview"
        let expected=URL(fileURLWithPath:"/System/Applications/Preview.app")
        let prior=NSRunningApplication.runningApplications(withBundleIdentifier:bundle).map{$0.processIdentifier}
        let config=NSWorkspace.OpenConfiguration()
        config.createsNewApplicationInstance=true
        config.arguments=["-ApplePersistenceIgnoreState","YES"]
        config.addsToRecentItems=false
        var launched:NSRunningApplication?
        NSWorkspace.shared.open([url],withApplicationAt:expected,configuration:config){app,_ in launched=app}
        guard let app=wait(6,{launched}),!prior.contains(app.processIdentifier),
              app.bundleIdentifier==bundle,app.bundleURL?.path==expected.path else {fail("target")}
        let root=AXNode.application(pid:app.processIdentifier)
        AXUIElementSetMessagingTimeout(root.element,1)
        var raised=false
        guard let w=wait(6,{()->AXNode? in
            guard let w=target(root,url) else {return nil}
            if !app.isActive && !raised {
                raised=true
                _=app.activate()
                _=w.perform(kAXRaiseAction)
            }
            return app.isActive ? w : nil
        }) else {fail("target")}
        move(root,w,url,pdf.pageCount,page,app)
        _=owned(url,sha)
        finish(["displayed":page,"page":page,"count":pdf.pageCount,"sha":sha,"excerpt":excerpt])
    }
}

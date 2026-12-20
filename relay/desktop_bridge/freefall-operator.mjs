// Build against the pinned Freefall modules. No general command, coordinate,
// file path or arbitrary keystroke can be supplied by a caller.
export const targetSource = String.raw`
import AppKit
import ApplicationServices
import CryptoKit
import FreefallClient
import FreefallCore

func respond(_ data: [String:Any]) -> Never {
    let encoded = try! JSONSerialization.data(withJSONObject:data)
    FileHandle.standardOutput.write(encoded)
    exit(0)
}
func fail(_ code:String) -> Never { respond(["error":code]) }
func require(_ check:Bool,_ code:String) { if !check { fail(code) } }
func wait<T>(_ code:String, seconds:Double=3, _ f:()->T?) -> T {
    let end = ProcessInfo.processInfo.systemUptime + seconds
    repeat {
        if let result=f() { return result }
        RunLoop.current.run(until:Date(timeIntervalSinceNow:0.06))
    } while ProcessInfo.processInfo.systemUptime < end
    fail(code)
}
func fingerprint(_ text:String)->String {
    SHA256.hash(data:Data(text.utf8)).map { String(format:"%02x",$0) }.joined()
}
let calcID="com.apple.calculator", textID="com.apple.TextEdit"
let pidAtStart = getppid()
let started = ProcessInfo.processInfo.systemUptime
func checkTakeover() {
    require(relayDesktopActive(),"locked")
    let elapsed = ProcessInfo.processInfo.systemUptime - started
    require(getppid()==pidAtStart && pidAtStart>1 && elapsed<taskTimeout && AXIsProcessTrusted(),"stopped")
    for event in [CGEventType.leftMouseDown,.rightMouseDown,.keyDown,.leftMouseDragged] {
        if CGEventSource.secondsSinceLastEventType(.hidSystemState,eventType:event)<elapsed {
            fail("input_takeover")
        }
    }
}

// Bind each step to one verified process and the same frontmost window.
// TextEdit must be editing our own file, even if it has other windows open.
final class Target {
    let app:NSRunningApplication
    let root:AXNode
    let window:AXNode
    let executor:Executor
    let identity:ProcessIdentity
    let doc:URL?
    static func focusedWindow(_ node:AXNode) -> AXNode? {
        guard let e=node.attr(kAXFocusedWindowAttribute), CFGetTypeID(e)==AXUIElementGetTypeID() else {return nil}
        return AXNode(e as! AXUIElement)
    }
    static func matches(_ w:AXNode, _ url:URL?) -> Bool {
        if let url=url {
            guard let raw=w.string(kAXDocumentAttribute),let path=URL(string:raw),path.isFileURL else {return false}
            return path.standardizedFileURL.resolvingSymlinksInPath().path == url.standardizedFileURL.resolvingSymlinksInPath().path
        }
        return w.role=="AXWindow" && w.subrole=="AXStandardWindow"
    }
    init(_ id:String, file:URL?=nil, allowLaunch:Bool=true, editor:String?=nil, preferRunning:Bool=false) {
        checkTakeover()
        let path = id==calcID ? "/System/Applications/Calculator.app" : "/System/Applications/TextEdit.app"
        let url=URL(fileURLWithPath:path)
        let apps=NSRunningApplication.runningApplications(withBundleIdentifier:id)
        require((id==textID || apps.count<=1) && apps.allSatisfy{$0.bundleURL?.path==path},"ambiguous")
        if !allowLaunch {require(apps.count==1,"source_changed")}
        let config=NSWorkspace.OpenConfiguration()
        config.activates=true
        var launched:NSRunningApplication?
        let ready:(NSRunningApplication?,Error?)->Void={app,error in
            guard error==nil else {fail("open")}
            launched=app
        }
        if let editor=editor {
            guard let instance=apps.first(where:{ app in
                guard let ident=ProcessIdentity.of(app.processIdentifier) else {return false}
                return editor=="\(ident.pid):\(ident.startSec):\(ident.startUsec)"
            }) else {fail("document")}
            let node=AXNode.application(pid:instance.processIdentifier)
            guard let w=Target.focusedWindow(node),Target.matches(w,file) else {fail("document")}
            _=instance.activate()
            _=w.perform(kAXRaiseAction)
            launched=instance
        } else if preferRunning, id==calcID, let instance=apps.first,
                  let w=Target.focusedWindow(AXNode.application(pid:instance.processIdentifier)),
                  Target.matches(w,nil), w.pid==instance.processIdentifier,
                  w.attr(kAXMinimizedAttribute) as? Bool == false, instance.isActive || instance.activate() {
            launched=instance
        } else if let file=file {
            config.createsNewApplicationInstance=true
            config.arguments=["-ApplePersistenceIgnoreState","YES"]
            NSWorkspace.shared.open([file],withApplicationAt:url,configuration:config,completionHandler:ready)
        } else {
            NSWorkspace.shared.openApplication(at:url,configuration:config,completionHandler:ready)
        }
        let running=wait("open",seconds:6){launched}
        guard running.bundleURL?.path==path,running.bundleIdentifier==id,
              let ident=ProcessIdentity.of(running.processIdentifier) else {fail("target")}
        let ax=AXNode.application(pid:ident.pid)
        AXUIElementSetMessagingTimeout(ax.element,1)
        var raised=false
        let w:AXNode=wait("window",seconds:8){
            checkTakeover()
            guard let win=Target.focusedWindow(ax),win.pid==ident.pid,Target.matches(win,file) else {return nil}
            // A freshly launched TextEdit can own the right window without
            // becoming active. Only raise our own new document, at most once.
            if !running.isActive && !raised && file != nil && editor==nil {
                raised=true
                _=running.activate()
                _=win.perform(kAXRaiseAction)
                return nil
            }
            guard running.isActive else {return nil}
            return win
        }
        app=running; root=ax; window=w; doc=file; identity=ident
        executor=Executor(mode:.background,targetApp:id,poster:NoKeys())
        check()
    }
    var token:String { "\(identity.pid):\(identity.startSec):\(identity.startUsec)" }
    func check(){
        checkTakeover()
        guard app.isActive, !app.isTerminated, ProcessIdentity.of(identity.pid)==identity,
              let w=Target.focusedWindow(root), CFEqual(window.element,w.element),
              Target.matches(w,doc), w.pid==identity.pid, !w.children.contains(where:{$0.role=="AXSheet"})
        else {fail("takeover")}
    }
    func perform(_ command:Command, on node:AXNode) {
        check()
        guard !node.isSecure, node.enabled, let snap=ElementReader.snapshot(node),
              let win=node.attr(kAXWindowAttribute), CFEqual(win,window.element) else {fail("control")}
        let r=executor.executeElement(command,node:node,expected:snap,mapping:nil,axOnly:true)
        require(r.ok && ["ax-press","ax-insert","ax-value","ax-focus"].contains(r.via),"execution")
        check()
    }
}
// Freefall can otherwise fall back to pid-targeted keyboard events on a
// failed typeElement. Fail closed instead of typing into a newly focused field.
final class NoKeys:EventPoster {
    func post(_ e:OSEvent,to target:PostTarget) throws { throw PostError.noPostAccess }
}

func controls(_ win:AXNode)->[AXNode] {
    var stack=[win], nodes=[AXNode]()
    while let n=stack.popLast(),nodes.count<200 {
        if n.isSecure {continue}
        nodes.append(n)
        if !["AXButton","AXTable","AXList","AXOutline","AXRow"].contains(n.role) {
            stack.append(contentsOf:n.children)
        }
    }
    return nodes
}

`;
export const keySource=String.raw`
let labels: [String:[String]] = [
    "AC":["ac","allclear","全部清除","全部清空","清除全部","清除所有","全清","清除所有内容"],
    "C":["c","clear","清除","清空","clearentry"],
    "+":["+","plus","add","addition","加","加号","加法"],
    "-":["-","−","minus","subtract","subtraction","减","减号","减法"],
    "*":["*","×","times","multiply","multiplication","乘","乘号","乘以","乘法"],
    "/":["/","÷","divide","division","除","除号","除以","除法"],
    "=":["=","equals","equal","result","等于","等号"]
]
func keyOf(_ n:AXNode) -> String? {
    for raw in [n.title,n.label,n.identifier,n.value ?? ""] {
        let name=raw.lowercased().replacingOccurrences(of:" ",with:"")
        if name.count==1, name.first?.isNumber==true {return name}
        for (key,values) in labels where values.contains(name) {return key}
    }
    return nil
}
func keypad(_ target:Target)->[String:AXNode] {
    var map=[String:AXNode]()
    for n in controls(target.window) where n.role=="AXButton" {
        if let key=keyOf(n) {map[key]=n}
    }
    return map
}
`;
export const rangeSource=String.raw`
func selectRange(_ field:AXNode, _ location:Int, _ length:Int) {
    var range=CFRange(location:location,length:length)
    guard let attr=AXValueCreate(.cfRange,&range),field.set(kAXSelectedTextRangeAttribute,attr),
          let r=field.attr(kAXSelectedTextRangeAttribute),CFGetTypeID(r)==AXValueGetTypeID(),
          AXValueGetValue(r as! AXValue,.cfRange,&range),range.location==location, range.length==length else {fail("selection")}
}

func isBold(_ field:AXNode) -> Bool {
    var range=CFRange(location:0,length:1)
    guard let attr=AXValueCreate(.cfRange,&range) else {return false}
    var data:CFTypeRef?
    guard AXUIElementCopyParameterizedAttributeValue(field.element,kAXAttributedStringForRangeParameterizedAttribute as CFString,attr,&data) == .success,
          let value=data as? NSAttributedString, value.length>0 else {return false}
    for (key,entry) in value.attributes(at:0,effectiveRange:nil) where key.rawValue.lowercased().contains("font") {
        if let font=entry as? NSFont, NSFontManager.shared.traits(of:font).contains(.boldFontMask) { return true }
        if let info=entry as? [String:Any] {
            for name in info.values.compactMap({$0 as? String}) where name.localizedCaseInsensitiveContains("bold") || name.contains("粗体") {return true}
        }
    }
    return false
}

`;

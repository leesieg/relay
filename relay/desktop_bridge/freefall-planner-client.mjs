// Scoped command sink for Freefall Brain. All choices (including app switches,
// button streams, edited text, selection and formatting) come from the planner.
// No user-supplied file paths, shell commands, clipboard, global input or URLs.
import {join} from 'node:path';
import {writeFileSync} from 'node:fs';
import {freefallCompiler} from './freefall-calculator.mjs';
import {targetSource,keySource,rangeSource} from './freefall-operator.mjs';

const swift=String.raw`
import ScreenCaptureKit
let taskTimeout=150.0
typealias Map = [String:Any]
func publish(_ object:Map) {
    var data=try! JSONSerialization.data(withJSONObject:object)
    data.append(10)
    FileHandle.standardOutput.write(data)
}
func pause(_ seconds:Double) { RunLoop.current.run(until:Date(timeIntervalSinceNow:seconds)) }
func editorField(_ t:Target)->AXNode {
    guard let field=t.window.first(maxNodes:130,where:{$0.role=="AXTextArea" && !$0.isSecure && $0.enabled}),
          field.pid==t.identity.pid,let win=field.attr(kAXWindowAttribute),CFEqual(win,t.window.element)
    else {fail("field")}
    return field
}
func fileFor(_ name:String)->URL {
    let root=URL(fileURLWithPath:FileManager.default.currentDirectoryPath,isDirectory:true)
    require(root.lastPathComponent.hasPrefix("v-") && root.deletingLastPathComponent().lastPathComponent=="freefall"
        && name.range(of:"^Relay-[0-9a-f]{16}\\.rtf$",options:.regularExpression) != nil,"folder")
    return root.appendingPathComponent(name)
}
func canonicalPath(_ url:URL)->String? {
    guard let buf=realpath(url.path,nil) else {return nil}
    defer {free(buf)}
    return String(cString:buf)
}
func safeFile(_ file:URL) {
    guard let attrs=try? FileManager.default.attributesOfItem(atPath:file.path),
          attrs[.type] as? FileAttributeType == .typeRegular, attrs[.referenceCount] as? Int == 1,
          let base=canonicalPath(URL(fileURLWithPath:FileManager.default.currentDirectoryPath)),
          canonicalPath(file)==base+"/"+file.lastPathComponent else {fail("document")}
}

// Resolve ScreenCaptureKit's window number from this PID and the AX frame.
// A topmost modal or ambiguous match must never expand the capture scope.
func camera(_ t:Target)->[Int]? {
    guard let frame=t.window.frame,let launch=t.app.launchDate,
        let rows=CGWindowListCopyWindowInfo([.optionOnScreenOnly,.excludeDesktopElements],kCGNullWindowID) as? [Map] else {fail("window")}
    let ids=rows.compactMap { row -> Int? in
        guard (row[kCGWindowOwnerPID as String] as? NSNumber)?.int32Value==t.identity.pid,
              row[kCGWindowLayer as String] as? Int==0,
              let raw=row[kCGWindowBounds as String] as? NSDictionary,let r=CGRect(dictionaryRepresentation:raw),
              abs(frame.minX-r.minX)<3,abs(frame.minY-r.minY)<3,abs(frame.width-r.width)<3,abs(frame.height-r.height)<3
        else {return nil}
        return row[kCGWindowNumber as String] as? Int
    }
    guard ids.count==1 && frame.width>=180 && frame.height>=150 else {return nil}
    return [ids[0],Int(t.identity.pid),Int(launch.timeIntervalSince1970*1000)]
}
// Capture only the native window already bound by this process. No external
// window number, rectangle, display capture or global input is accepted.
@MainActor func frameWindow(_ ids:[Int],_ bundle:String) async throws -> SCWindow? {
    let content=try await SCShareableContent.excludingDesktopWindows(true,onScreenWindowsOnly:true)
    return content.windows.first { w in
        Int(w.windowID)==ids[0] && w.isOnScreen && w.windowLayer==0 &&
        w.owningApplication?.bundleIdentifier==bundle && w.owningApplication?.processID==pid_t(ids[1]) &&
        w.frame.width>=180 && w.frame.height>=150
    }
}
func capture(_ t:Target,_ ids:[Int])->(Int,Int,Data) {
    let bundle=t.doc==nil ? calcID:textID
    var result:(Int,Int,Data)?
    Task { @MainActor in
        for attempt in 0..<3 {
            t.check()
            do {
                if let w=try await frameWindow(ids,bundle) {
                    let scale=min(512/w.frame.width,420/w.frame.height,2)
                    let cfg=SCStreamConfiguration()
                    cfg.width=Int((scale*w.frame.width).rounded())
                    cfg.height=Int((scale*w.frame.height).rounded())
                    cfg.showsCursor=false
                    cfg.ignoreShadowsSingleWindow=true
                    t.check()
                    guard camera(t)==ids else {fail("camera")}
                    let cg=try await SCScreenshotManager.captureImage(contentFilter:SCContentFilter(desktopIndependentWindow:w),configuration:cfg)
                    t.check()
                    guard let next=try await frameWindow(ids,bundle), w.frame==next.frame, w.title==next.title else {
                        if attempt==2 {fail("frame_changed")}
                        try await Task.sleep(nanoseconds:100_000_000)
                        continue
                    }
                    guard cg.width==cfg.width, cg.height==cfg.height else {fail("frame_size")}
                    guard let data=NSBitmapImageRep(cgImage:cg).representation(using:.jpeg,properties:[.compressionFactor:0.88])
                    else {fail("capture")}
                    result=(cg.width,cg.height,data)
                    return
                }
            } catch {
                if attempt==2 {fail("capture")}
            }
            // Retry only acquisition, never the action that produced this view.
            if attempt<2 {try? await Task.sleep(nanoseconds:100_000_000)}
        }
        fail("capture")
    }
    return wait("capture",seconds:6){checkTakeover();return result}
}
func symbol(_ n:AXNode)->String? {
    let ids=["Decimal":".","Percent":"%","Negate":"±","Delete":"⌫","AllClear":"C","Clear":"C"]
    let key=ids[n.identifier] ?? keyOf(n)
    return key=="AC" ? "C" : key
}
func keys(_ nodes:[AXNode])->[String:AXNode] {
    var result=[String:AXNode]()
    for n in nodes where n.role=="AXButton" && n.enabled {
        if let key=symbol(n) { result[key]=n }
    }
    return result
}
func readout(_ nodes:[AXNode])->String {
    var values=[String]()
    for n in nodes where ["AXStaticText","AXTextField","AXTextArea"].contains(n.role) {
        if n.parent?.role=="AXButton" {continue}
        if let v=n.value, !v.isEmpty {values.append(String(v.prefix(120)))}
    }
    return values.joined(separator:" | ")
}
let menuLabels:[String:[String]]=[
    "bold":["Bold","粗体","粗體","加粗"], "italic":["Italic","斜体","斜體"],
    "underline":["Underline","下划线","底線"],"center":["Center","居中","居中对齐","置中"],
    "left":["Align Left","左对齐","靠左對齊"],"right":["Align Right","右对齐","靠右對齊"],
    "save":["Save","存储","保存","儲存"]]
func menu(_ t:Target,_ name:String)->AXNode? {
    guard let labels=menuLabels[name],let raw=t.root.attr(kAXMenuBarAttribute),
          CFGetTypeID(raw)==AXUIElementGetTypeID() else {return nil}
    return AXNode(raw as! AXUIElement).first(maxNodes:700){
        $0.role=="AXMenuItem" && labels.contains($0.title) && $0.pid==t.identity.pid
    }
}
func selection(_ field:AXNode)->CFRange? {
    var range=CFRange()
    guard let attr=field.attr(kAXSelectedTextRangeAttribute), CFGetTypeID(attr)==AXValueGetTypeID(),
          AXValueGetValue(attr as! AXValue,.cfRange,&range) else {return nil}
    return range
}
func formatSummary(_ field:AXNode, _ text:String)->[String] {
    var info=[String]()
    var range=CFRange(location:0,length:text.utf16.count)
    var data:CFTypeRef?
    guard range.length>0, let attr=AXValueCreate(.cfRange,&range),
        AXUIElementCopyParameterizedAttributeValue(field.element,kAXAttributedStringForRangeParameterizedAttribute as CFString,attr,&data) == .success,
        let rich=data as? NSAttributedString,rich.string==text else {return []}
    rich.enumerateAttributes(in:NSRange(location:0,length:rich.length),options:[]){ attrs,r,_ in
        if info.count>=20 {return}
        var styles=[String]()
        for (key,v) in attrs {
            let value=String(describing:v).lowercased()
            if key.rawValue.lowercased().contains("font") {
                if value.contains("bold") || value.contains("粗体") {styles.append("bold")}
                if value.contains("italic") || value.contains("oblique") {styles.append("italic")}
            }
            if key.rawValue.lowercased().contains("underline") {styles.append("underline")}
        }
        if !styles.isEmpty {info.append(styles.joined(separator:",")+":"+String((text as NSString).substring(with:r).prefix(64)))}
    }
    return info
}

final class Workspace {
    var target:Target?
    var doc:String?
    var editor:String?
    var previous:String?
    var lastStamp:String?
    var saved=false
    func activate(_ name:String, fresh:Bool=false) {
        if let current=target {current.check()}
        if name=="Calculator" {
            target=Target(calcID,preferRunning:true)
        } else if name=="TextEdit" {
            if fresh || doc==nil {
                let name="Relay-"+UUID().uuidString.lowercased().replacingOccurrences(of:"-",with:"").prefix(16)+".rtf"
                let path=fileFor(name)
                let blank=#"{\rtf1\ansi\deff0{\fonttbl{\f0 Helvetica;}}\f0\fs28 }"#
                do {try Data(blank.utf8).write(to:path,options:.withoutOverwriting)} catch {fail("folder")}
                doc=name; editor=nil; previous=nil; saved=false
            }
            guard let filename=doc else {fail("document")}
            let file=fileFor(filename)
            safeFile(file)
            let t=Target(textID,file:file,editor:editor)
            if editor==nil {
                let _:Bool=wait("field"){
                    t.check()
                    return t.window.first(maxNodes:130,where:{$0.role=="AXTextArea" && $0.enabled && !$0.isSecure && $0.value != nil}) != nil ? true:nil
                }
            }
            t.check()
            let field=editorField(t)
            guard let text=field.value, text.utf16.count<=5000 else {fail("document")}
            if let prior=previous {require(fingerprint(text)==prior,"document")}
            else {require(text.isEmpty,"document")}
            require(field.set(kAXFocusedAttribute,kCFBooleanTrue),"field")
            editor=t.token
            target=t
        } else {fail("invalid")}
        pause(0.14)
    }
    func observe()->Map {
        guard let t=target else {fail("target")}
        t.check()
        let ids=wait("camera",seconds:4){camera(t)}
        var reply:Map=["camera":ids,"bundle":t.app.bundleIdentifier!]
        if t.doc==nil {
            let nodes=controls(t.window)
            let symbols=keys(nodes).keys.sorted().joined()
            require(!symbols.isEmpty,"keypad")
            reply["app"]="Calculator"; reply["keys"]=symbols; reply["display"]=readout(nodes)
        } else {
            let field=editorField(t)
            guard let value=field.value, value.utf16.count<=5000 else {fail("document")}
            guard let focus=t.root.focused,CFEqual(focus.element,field.element) else {fail("field")}
            reply["focus"]=["role":field.role,"title":field.title]
            reply["app"]="TextEdit"; reply["text"]=value; reply["styles"]=formatSummary(field,value)
            reply["saved"]=saved
            if let r=selection(field){reply["cursor"]=[r.location,r.length]}
            previous=fingerprint(value)
        }
        if let doc=doc,let editor=editor,let digest=previous {
            reply["document"]=["doc":doc,"editor":editor,"digest":digest]
        }
        let stamp=fingerprint(String(decoding:try! JSONSerialization.data(withJSONObject:reply,options:.sortedKeys),as:UTF8.self))
        reply["stamp"]=stamp
        t.check()
        return reply
    }
    func apply(_ req:Map)->String? {
        guard let name=req["action"] as? String,let value=req["value"] as? String,
              let anchor=req["target"] as? String,value.utf16.count<=1500,anchor.utf16.count<=500 else {fail("invalid")}
        if let stamp=lastStamp {
            guard req["stamp"] as? String==stamp else {fail("stale")}
            if name != "observe" {require(observe()["stamp"] as? String==stamp,"stale")}
        }
        if name=="observe" {return nil}
        if name=="open" {activate(value);return nil}
        guard let t=target else {fail("target")}
        t.check()
        if name=="keys" {
            require(t.doc==nil && !value.isEmpty && value.count<=48,"invalid")
            let buttons=keys(controls(t.window))
            if !value.allSatisfy({buttons[String($0)] != nil}) {return "missing_key"}
            for c in value {
                guard let b=buttons[String(c)],b.enabled,b.role=="AXButton",symbol(b)==String(c) else {fail("keypad")}
                t.perform(.pressElement(n:1),on:b)
                usleep(30000)
            }
            pause(0.10)
            return nil
        }
        guard let file=t.doc else {fail("invalid")}
        safeFile(file)
        if name=="new" {activate("TextEdit",fresh:true);return nil}
        let field=editorField(t)
        guard let before=field.value,let focus=t.root.focused,CFEqual(focus.element,field.element),
              fingerprint(before)==previous else {fail("document")}
        let content=before as NSString
        var chosen=NSRange(location:content.length,length:0)
        if name=="prepend" {chosen.location=0}
        if name=="replace" || (menuLabels[name] != nil && name != "save") {
            if anchor=="*" {chosen=NSRange(location:0,length:content.length)}
            else {
                if anchor.isEmpty {return "need_target"}
                chosen=content.range(of:anchor)
                if chosen.location==NSNotFound {return "target_missing"}
                if content.range(of:anchor,options:.backwards).location != chosen.location {return "ambiguous_selection"}
            }
        }
        if name != "save" {
            selectRange(field,chosen.location,chosen.length)
            require(field.value==before && (field.string(kAXSelectedTextAttribute) ?? "")==content.substring(with:chosen),"selection")
        }
        t.check()
        if ["append","replace","prepend"].contains(name) {
            let after=content.replacingCharacters(in:chosen,with:value)
            require(!value.isEmpty && after.utf16.count<=5000,"invalid")
            require(field.set(kAXSelectedTextAttribute,value as CFString),"execution")
            pause(0.1)
            require(field.value==after,"text_result")
            saved=false
        } else {
            guard let item=menu(t,name) else {return "menu_unavailable"}
            t.check()
            require(item.perform(kAXPressAction),"execution")
            pause(0.20)
            require(field.value==before,"document")
            if name=="save" {
                let _:Bool=wait("save"){
                    guard let bytes=try? Data(contentsOf:file),
                        let rich=NSAttributedString(rtf:bytes,documentAttributes:nil),rich.string==before else {return nil}
                    return true
                }
                saved=true
            } else {saved=false}
        }
        t.check()
        return nil
    }
}
@main struct Interactive {
    static func main(){
        require(relayDesktopActive(),"locked")
        _=NSApplication.shared
        checkTakeover()
        require(AXIsProcessTrusted(),"permission")
        require(CGPreflightScreenCaptureAccess(),"screen_permission")
        let space=Workspace()
        while let line=readLine() {
            checkTakeover()
            guard let req=try? JSONSerialization.jsonObject(with:Data(line.utf8)) as? Map else {fail("invalid")}
            if space.target==nil, let doc=req["document"] as? [String:String] {
                guard let name=doc["doc"],let id=doc["editor"],let hash=doc["digest"] else {fail("document")}
                space.doc=name; space.editor=id; space.previous=hash
            }
            let issue=space.apply(req)
            var state=space.observe()
            var jpeg:Data?
            if req["action"] as? String=="observe" {
                require(state["stamp"] as? String==space.lastStamp,"stale")
            } else {
                guard let t=space.target,let ids=state["camera"] as? [Int] else {fail("camera")}
                let start=ProcessInfo.processInfo.systemUptime
                let (width,height,data)=capture(t,ids)
                let after=space.observe()
                require((after["stamp"] as? String)==(state["stamp"] as? String),"observation_changed")
                state["captureMs"]=Int((ProcessInfo.processInfo.systemUptime-start)*1000)
                state["frame"]=[width,height,data.count]
                jpeg=data
            }
            space.lastStamp=state["stamp"] as? String
            if let problem=issue {state["issue"]=problem}
            publish(state)
            if let bytes=jpeg {FileHandle.standardOutput.write(bytes)}
        }
    }
}
`;

export function buildPlanner(base){
  const {out,compile}=freefallCompiler(base);
  const input=join(out,'relay-planner.swift');
  writeFileSync(input,targetSource+keySource+rangeSource+swift);
  compile('-parse-as-library',input,'-L',out,'-lFreefallClient','-lFreefallCore','-o',join(out,'relay-planner'));
}

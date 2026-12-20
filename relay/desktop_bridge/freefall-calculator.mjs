// macOS helper. Compile against Freefall's original overlay. No AX, input
// events, full-display filter or screenshot files. stdout is a private pipe.
import { execFileSync } from 'node:child_process';
import { existsSync, mkdirSync, readdirSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';

const source = String.raw`
import AppKit
import ScreenCaptureKit
import CryptoKit
import FreefallClient

@main struct WindowHelper {
    // Bundle ID and installation path are both required. A client cannot add applications.
    static let allowed: [String: (String, String)] = [
        "com.apple.calculator": ("计算器", "/System/Applications/Calculator.app"),
    ]
    struct Target {
        let window: SCWindow
        let app: NSRunningApplication
        let bundle: String
        let name: String
        let id: [Int]
        var descriptor: [String:Any] {
            ["id":id, "bundle":bundle, "name":name, "title":String((window.title ?? "").prefix(140))]
        }
        var frameID: [Int] {
            let rect = window.frame
            let scale = min(2, 1344 / max(rect.width, rect.height))
            // Reject pointer placement after the user moved or retitled the window.
            let raw = "\(rect)" + (window.title ?? "")
            let stamp = SHA256.hash(data: Data(raw.utf8)).prefix(6).reduce(0) { $0 * 256 + Int($1) }
            return [id[0], id[1], Int((rect.width*scale).rounded()), Int((rect.height*scale).rounded()), id[2], stamp]
        }
    }
    static func fail(_ message: String) -> Never {
        FileHandle.standardError.write(Data((message + "\n").utf8))
        exit(1)
    }

    @MainActor static func windows(_ bundle: String? = nil) async throws -> [Target] {
        guard relayDesktopActive() else { fail("locked") }
        guard CGPreflightScreenCaptureAccess() else { fail("screen_permission") }
        let content = try await SCShareableContent.excludingDesktopWindows(true, onScreenWindowsOnly: true)
        return content.windows.compactMap { w in
            // Stage Manager may expose the very same window as a tiny named
            // thumbnail. It can be selected, but never used as a source frame.
            let normal = w.frame.width >= 180 && w.frame.height >= 150
            let staged = w.frame.width >= 8 && w.frame.height >= 12 && !(w.title ?? "").isEmpty
            guard w.isOnScreen, w.windowLayer == 0, normal || staged,
                  let owner = w.owningApplication, bundle == nil || owner.bundleIdentifier == bundle,
                  let (name, path) = allowed[owner.bundleIdentifier],
                  let app = NSRunningApplication(processIdentifier: owner.processID),
                  app.bundleIdentifier == owner.bundleIdentifier, !app.isHidden, !app.isTerminated,
                  let launched = app.launchDate, let url = app.bundleURL,
                  url.resolvingSymlinksInPath().path == URL(fileURLWithPath:path).resolvingSymlinksInPath().path
            else { return nil }
            let id = [Int(w.windowID), Int(owner.processID), Int(launched.timeIntervalSince1970 * 1000)]
            return Target(window:w, app:app, bundle:owner.bundleIdentifier, name:name, id:id)
        }
    }

    @MainActor static func exact(_ bundle: String, _ id: [Int]) async throws -> Target {
        guard allowed[bundle] != nil, id.count == 3 else { fail("stale_window") }
        guard let target = try await windows(bundle).first(where: { $0.id == id })
        else { fail("stale_window") }
        return target
    }

    @MainActor static func readable(_ target: Target) async throws -> Target {
        let rect = target.window.frame
        if rect.width >= 180 && rect.height >= 150 { return target }
        // ScreenCaptureKit and CoreGraphics both return the thumbnail size.
        // Activate only after an authorized question, never when listing.
        if !target.app.isActive { _ = target.app.activate(options: []) }
        var prior = CGRect.zero
        for _ in 0..<22 {
            try await Task.sleep(nanoseconds:120_000_000)
            guard let active = try? await exact(target.bundle, target.id) else { continue }
            let frame = active.window.frame
            if frame.width >= 180 && frame.height >= 150 && frame == prior { return active }
            prior = frame
        }
        fail("window_too_small")
    }

    // An app can have several documents. Its PID alone does not establish that
    // the requested one is in front. Don't point through an overlapping window.
    @MainActor static func visible(_ target: Target, at point: CGPoint) -> Bool {
        let pid = target.app.processIdentifier
        guard NSWorkspace.shared.frontmostApplication?.processIdentifier == pid,
              let rows = CGWindowListCopyWindowInfo([.optionOnScreenOnly,.excludeDesktopElements],
                                                     kCGNullWindowID) as? [[String:Any]] else { return false }
        for row in rows {
            guard let number = row[kCGWindowNumber as String] as? Int,
                  let owner = row[kCGWindowOwnerPID as String] as? Int,
                  owner != Int(getpid()), let layer = row[kCGWindowLayer as String] as? Int,
                  layer >= 0, (row[kCGWindowAlpha as String] as? Double ?? 1) > 0
            else { continue }
            if number == target.id[0] { return owner == Int(pid) }
            if layer == 0 && owner == Int(pid) { return false }
            if let bounds = row[kCGWindowBounds as String] as? NSDictionary,
               let rect = CGRect(dictionaryRepresentation: bounds), rect.contains(point) { return false }
        }
        return false
    }

    static func output(_ obj: Any) throws {
        FileHandle.standardOutput.write(try JSONSerialization.data(withJSONObject:obj))
    }
    @MainActor static func main() async {
        guard relayDesktopActive() else { fail("locked") }
        if CommandLine.arguments == [CommandLine.arguments[0],"--check-session"] { return }
        let app = NSApplication.shared
        app.setActivationPolicy(.accessory)
        let arguments = CommandLine.arguments
        guard arguments.count >= 2 else { fail("invalid_mode") }
        let mode = arguments[1]
        do {
            if mode == "--list" {
                let targets = try await windows()
                try output(["apps":allowed.values.map { $0.0 }.sorted(), "items":targets.map { $0.descriptor }])
                return
            }
            if mode == "--identify" {
                let targets = try await windows("com.apple.calculator")
                guard targets.count == 1 else { fail("calculator_unavailable") }
                try output(targets[0].descriptor)
                return
            }
            guard arguments.count >= 6 else { fail("stale_window") }
            let bundle = arguments[2]
            let args = arguments.dropFirst(3).compactMap { Int($0) }
            guard args.count == arguments.count-3 else { fail("stale_window") }
            let id = mode == "--point" && args.count == 8 ? [args[0],args[1],args[4]] : args
            var target = try await exact(bundle,id)
            if mode == "--capture" { target = try await readable(target) }
            let rect = target.window.frame, frameID = target.frameID
            let width = frameID[2], height = frameID[3]
            if mode == "--verify" { try output(target.descriptor); return }
            if mode == "--capture" {
                let config = SCStreamConfiguration()
                config.width = width
                config.height = height
                config.showsCursor = false
                config.ignoreShadowsSingleWindow = true
                let filter = SCContentFilter(desktopIndependentWindow: target.window)
                let cg = try await SCScreenshotManager.captureImage(contentFilter: filter, configuration: config)
                guard try await exact(bundle,id).frameID == frameID else { fail("stale_window") }
                guard cg.width == width, cg.height == height,
                      let jpg = NSBitmapImageRep(cgImage: cg).representation(using: .jpeg, properties: [.compressionFactor: 0.95])
                else { fail("invalid_frame") }
                try output(frameID)
                FileHandle.standardOutput.write(Data([10]))
                FileHandle.standardOutput.write(jpg)
                return
            }
            guard mode == "--point", args.count == 8, Array(args.prefix(6)) == frameID,
                  (0..<width).contains(args[6]), (0..<height).contains(args[7])
            else { fail("stale_window") }
            let p = CGPoint(x: rect.minX + CGFloat(args[6]) * rect.width / CGFloat(width),
                            y: rect.minY + CGFloat(args[7]) * rect.height / CGFloat(height))
            if !target.app.isActive { _ = target.app.activate(options: []) }
            for _ in 0..<18 {
                if visible(target, at:p) { break }
                try await Task.sleep(nanoseconds:100_000_000)
            }
            guard visible(target, at:p) else { fail("not_foreground") }
            guard try await exact(bundle,id).frameID == frameID else { fail("stale_window") }
            let overlay = OverlayController()
            overlay.show()
            defer { overlay.hide() }
            overlay.model.point(to:p, hold:9)
            var landed = false
            for i in 1...40 {
                try await Task.sleep(nanoseconds:200_000_000)
                guard visible(target, at:p) else { if !landed { fail("not_foreground") }; return }
                guard let current = try? await exact(bundle,id), current.frameID == frameID
                else { if !landed { fail("stale_window") }; return }
                if !landed && i >= 4 {
                    let tip = overlay.model.pose.tip
                    if hypot(tip.x - p.x, tip.y - p.y) > 3 {
                        if i >= 12 { fail("overlay_missed") }
                        continue
                    }
                    landed = true
                    FileHandle.standardOutput.write(Data("landed\n".utf8))
                }
            }
        } catch { fail("capture_or_overlay_failed") }
    }
}
`;

export function freefallCompiler(base) {
  const out = join(base, 'swift-out');
  mkdirSync(out, {recursive:true});
  const flags = ['-target','arm64-apple-macosx14.0','-sdk',
    execFileSync('xcrun',['--sdk','macosx','--show-sdk-path'],{encoding:'utf8'}).trim(),
    '-swift-version','5','-module-cache-path',join(base,'clang-cache'),'-I',out,'-j','4'];
  // Some CLT installations ship the same SwiftBridging module map twice.
  const include = '/Library/Developer/CommandLineTools/usr/include/swift';
  if (['module.modulemap','bridging.modulemap'].every(f=>existsSync(join(include,f)))) {
    const empty = join(out,'empty.modulemap'), vfs = join(base,'overlay.json');
    writeFileSync(empty,'');
    writeFileSync(vfs,JSON.stringify({version:0,roots:[{type:'file',
      name:join(include,'module.modulemap'),'external-contents':empty}]}));
    flags.push('-vfsoverlay',vfs,'-Xcc','-ivfsoverlay','-Xcc',vfs);
  }
  const compile = (...args)=>execFileSync('swiftc',[...flags,...args],{cwd:base,stdio:'inherit'});
  for (const name of ['FreefallCore','FreefallClient']) {
    const library = join(out,'lib'+name+'.a');
    if (existsSync(library) && existsSync(join(out,name+'.swiftmodule'))) continue;
    const dir = join(base,'source/app/Sources',name);
    const files = [dir,...(name==='FreefallClient'?[join(dir,'UI')]:[])].flatMap(folder=>
      readdirSync(folder).filter(f=>f.endsWith('.swift')).sort().map(f=>join(folder,f)));
    compile('-emit-module','-emit-library','-static','-module-name',name,
      '-emit-module-path',join(out,name+'.swiftmodule'),...files,'-o',library);
  }
  return {out,compile:(...args)=>compile(join(import.meta.dirname,'session.swift'),...args)};
}

export function buildCalculator(base) {
  const {out,compile} = freefallCompiler(base);
  const input = join(out,'relay-windows.swift');
  writeFileSync(input,source);
  compile('-parse-as-library',input,'-L',out,'-lFreefallClient','-lFreefallCore','-o',join(out,'relay-windows'));
}

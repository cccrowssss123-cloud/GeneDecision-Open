import AppKit
import WebKit

@MainActor
final class Workbench: NSObject, NSApplicationDelegate, NSWindowDelegate, WKNavigationDelegate, WKUIDelegate,
                       WKScriptMessageHandlerWithReply, WKScriptMessageHandler {
    private let home = Bundle.main.bundleURL.deletingLastPathComponent()
    private lazy var original = home.appendingPathComponent("Projects", isDirectory: true)
    private lazy var restored = original.appendingPathComponent("Restored", isDirectory: true)
    private lazy var library = original
    private lazy var assets = Bundle.main.resourceURL!.appendingPathComponent("Interface", isDirectory: true)
    private lazy var startPage = assets.appendingPathComponent("index.html")
    private var window: NSWindow!
    private var view: WKWebView!
    private var engine: Engine?
    private var loading = false
    private var closing = false
    private var quitting = false
    private var pending = 0
    private let manager = FileManager.default

    func applicationDidFinishLaunching(_ notification: Notification) {
        signal(SIGPIPE, SIG_IGN)
        NSApp.disableRelaunchOnLogin()
        NSApp.setActivationPolicy(.regular)
        let size = NSRect(x: 0, y: 0, width: 1340, height: 880)
        window = NSWindow(contentRect: size, styleMask: [.titled, .closable, .miniaturizable, .resizable],
                          backing: .buffered, defer: false)
        window.delegate = self
        window.title = "GeneDecision"
        window.minSize = NSSize(width: 880, height: 640)
        window.isRestorable = false
        window.isReleasedWhenClosed = false
        window.center()
        let config = WKWebViewConfiguration()
        config.websiteDataStore = .nonPersistent()
        config.preferences.javaScriptCanOpenWindowsAutomatically = false
        config.userContentController.addScriptMessageHandler(self, contentWorld: .page, name: "genedecision")
        config.userContentController.add(self, name: "reveal")
        #if CHECK_UI
        config.userContentController.addScriptMessageHandler(self, contentWorld: .page, name: "checkpoint")
        #endif
        view = WKWebView(frame: size, configuration: config)
        view.navigationDelegate = self
        view.uiDelegate = self
        view.allowsBackForwardNavigationGestures = false
        window.contentView = view
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
        #if CHECK_UI
        original = home.appendingPathComponent("SyntheticProjects-" + UUID().uuidString, isDirectory: true)
        #endif
        openLibrary(original)
        #if CHECK_UI
        DispatchQueue.main.asyncAfter(deadline: .now() + 90) { self.finishCheck("timeout") }
        #endif
    }

    private func openLibrary(_ directory: URL) {
        do {
            let fresh = try Engine(directory)
            let prior = engine
            engine = fresh
            prior?.stop()
            library = directory
            window.title = directory == original ? "GeneDecision" : "GeneDecision · 已恢复的项目库"
            setupMenu()
            view.loadFileURL(startPage, allowingReadAccessTo: assets)
        } catch {
            _ = alert("无法打开工作台", "请确认应用与 Projects 文件夹在可写的个人目录，且应用文件完整。")
        }
    }

    private func setupMenu() {
        let menu = NSMenu()
        func group(_ name: String) -> NSMenu {
            let item = NSMenuItem()
            let sub = NSMenu(title: name)
            menu.addItem(item)
            item.submenu = sub
            return sub
        }
        let app = group("GeneDecision")
        app.addItem(withTitle: "关于 GeneDecision", action: #selector(NSApplication.orderFrontStandardAboutPanel(_:)), keyEquivalent: "")
        app.addItem(.separator())
        app.addItem(withTitle: "隐藏 GeneDecision", action: #selector(NSApplication.hide(_:)), keyEquivalent: "h")
        app.addItem(withTitle: "退出 GeneDecision", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        let file = group("文件")
        file.addItem(withTitle: "新建项目…", action: #selector(createProject), keyEquivalent: "n").target = self
        file.addItem(withTitle: "在访达中显示项目文件夹", action: #selector(reveal), keyEquivalent: "").target = self
        file.addItem(.separator())
        file.addItem(withTitle: "从备份恢复到新目录…", action: #selector(restoreBackup), keyEquivalent: "").target = self
        let originalItem = file.addItem(withTitle: "原始项目库", action: #selector(switchLibrary(_:)), keyEquivalent: "")
        originalItem.target = self
        originalItem.state = library == original ? .on : .off
        let names = Engine.isPrivateDirectory(restored) ? ((try? manager.contentsOfDirectory(atPath: restored.path)) ?? []) : []
        for name in names.sorted().reversed() where name.range(of: #"^\d{8}-\d{6}-[A-F0-9]{8}$"#, options: .regularExpression) != nil {
            let item = file.addItem(withTitle: "恢复记录 " + name, action: #selector(switchLibrary(_:)), keyEquivalent: "")
            item.representedObject = name
            item.target = self
            item.state = library.lastPathComponent == name ? .on : .off
        }
        file.addItem(.separator())
        file.addItem(withTitle: "关闭窗口", action: #selector(NSWindow.performClose(_:)), keyEquivalent: "w")
        let edit = group("编辑")
        for (name,selector,key) in [("撤销","undo:","z"),("重做","redo:","Z"),("剪切","cut:","x"),
                                   ("复制","copy:","c"),("粘贴","paste:","v"),("全选","selectAll:","a")] {
            edit.addItem(withTitle: name, action: NSSelectorFromString(selector), keyEquivalent: key)
        }
        let windowMenu = group("窗口")
        windowMenu.addItem(withTitle: "最小化", action: #selector(NSWindow.performMiniaturize(_:)), keyEquivalent: "m")
        windowMenu.addItem(withTitle: "缩放", action: #selector(NSWindow.performZoom(_:)), keyEquivalent: "")
        NSApp.mainMenu = menu
    }

    private func alert(_ title: String, _ text: String, confirm: String? = nil) -> Bool {
        let box = NSAlert()
        box.messageText = title
        box.informativeText = text
        box.addButton(withTitle: confirm == nil ? "好" : "取消")
        if let confirm { box.addButton(withTitle: confirm) }
        return box.runModal() == .alertSecondButtonReturn
    }

    private func canLeave(_ completion: @escaping (Bool) -> Void) {
        if loading || pending != 0 {
            _ = alert("仍在处理", "请等待当前本地操作完成。")
            completion(false)
            return
        }
        view.evaluateJavaScript("Boolean(window.GD?.ui?.dirty || document.querySelector('dialog[open] form'))") { result, _ in
            if (result as? Bool) == true {
                completion(self.alert("仍有未保存的编辑", "要保留修改，请先返回工作台保存。", confirm: "放弃未保存的编辑"))
            } else { completion(true) }
        }
    }

    func windowShouldClose(_ sender: NSWindow) -> Bool {
        if closing { return true }
        NSApp.terminate(nil)
        return false
    }

    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        if closing || view == nil { return .terminateNow }
        if !quitting {
            quitting = true
            DispatchQueue.main.async {
                self.canLeave { ok in
                    self.quitting = false
                    self.closing = ok
                    NSApp.reply(toApplicationShouldTerminate: ok)
                }
            }
        }
        return .terminateLater
    }

    func applicationWillTerminate(_ notification: Notification) {
        engine?.stop()
    }

    @objc private func createProject() {
        view.evaluateJavaScript("if (!document.querySelector('dialog[open]') && !GD.ui.busy) { if(GD.ui.dirty){GD.leaveReview(()=>GD.projectForm(false))} else {GD.projectForm(false)} }")
    }

    @objc private func reveal() { NSWorkspace.shared.open(library) }

    @objc private func switchLibrary(_ sender: NSMenuItem) {
        let destination = (sender.representedObject as? String).map { restored.appendingPathComponent($0, isDirectory:true) } ?? original
        if destination == library { return }
        guard destination == original || (Engine.isPrivateDirectory(restored) && Engine.isPrivateDirectory(destination)) else {
            _ = alert("无法切换项目库", "请检查恢复记录是否还在原目录，以及访问权限是否已更改。")
            return
        }
        canLeave { if $0 { self.openLibrary(destination) } }
    }

    @objc private func restoreBackup() {
        canLeave { allowed in
            guard allowed else { return }
            let picker = NSOpenPanel()
            picker.title = "选择由 GeneDecision 生成且来源可信的备份文件夹"
            picker.prompt = "恢复到新目录"
            picker.directoryURL = self.library.appendingPathComponent("Exports")
            picker.canChooseDirectories = true
            picker.canChooseFiles = false
            picker.allowsMultipleSelection = false
            guard picker.runModal() == .OK, let backup = picker.url else { return }
            let clock = DateFormatter()
            clock.locale = Locale(identifier: "en_US_POSIX")
            clock.dateFormat = "yyyyMMdd-HHmmss"
            let destination = self.restored.appendingPathComponent(clock.string(from: Date()) + "-" + UUID().uuidString.prefix(8),
                                                                    isDirectory: true)
            do {
                let proc = try Engine.configure(destination, restoring: backup)
                proc.standardInput = FileHandle.nullDevice
                proc.standardOutput = FileHandle.nullDevice
                proc.terminationHandler = { job in
                    DispatchQueue.main.async {
                        self.loading = false
                        self.view.isHidden = false
                        if job.terminationStatus == 0 {
                            self.openLibrary(destination)
                            _ = self.alert("已恢复到新的项目库", "原有项目保持不变。你可以从文件菜单切换。下次启动默认打开原始项目库。")
                        } else {
                            self.window.title = self.library == self.original ? "GeneDecision" : "GeneDecision · 已恢复的项目库"
                            _ = self.alert("恢复未完成", "请核对备份文件夹、完整性及可用磁盘空间。现有项目不受影响。")
                        }
                    }
                }
                try proc.run()
                self.loading = true
                self.view.isHidden = true
                self.window.title = "正在校验并恢复备份…"
            } catch { _ = self.alert("无法读取备份", "请确认本机备份可读。") }
        }
    }

    func webView(_ webView: WKWebView, decidePolicyFor navigationAction: WKNavigationAction,
                 decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        let url = navigationAction.request.url
        let allowed = navigationAction.targetFrame?.isMainFrame == true &&
            url?.isFileURL == true && url?.standardizedFileURL.path == startPage.standardizedFileURL.path
        decisionHandler(allowed ? .allow : .cancel)
    }

    func webView(_ webView: WKWebView, runOpenPanelWith parameters: WKOpenPanelParameters,
                 initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping ([URL]?) -> Void) {
        guard frame.isMainFrame else { completionHandler(nil); return }
        let panel = NSOpenPanel()
        panel.allowsMultipleSelection = false
        panel.canChooseDirectories = false
        panel.canChooseFiles = true
        panel.beginSheetModal(for: window) { response in completionHandler(response == .OK ? panel.urls : nil) }
    }

    private func trusted(_ message: WKScriptMessage) -> Bool {
        message.frameInfo.isMainFrame && message.webView === view && view.url?.isFileURL == true &&
            view.url?.standardizedFileURL.path == startPage.standardizedFileURL.path
    }

    func userContentController(_ controller: WKUserContentController, didReceive message: WKScriptMessage,
                               replyHandler: @escaping (Any?, String?) -> Void) {
        guard trusted(message), let body = message.body as? String, let engine, !loading else {
            replyHandler(nil,"UNAVAILABLE")
            return
        }
        #if CHECK_UI
        if message.name == "checkpoint" {
            saveCheck(body, replyHandler)
            return
        }
        #endif
        pending += 1
        engine.request(body) { result in
            self.pending -= 1
            replyHandler(result, nil)
        }
    }

    func userContentController(_ controller: WKUserContentController, didReceive message: WKScriptMessage) {
        guard trusted(message), message.name == "reveal", let relative = message.body as? String else { return }
        if relative.isEmpty { reveal(); return }
        guard relative.range(of: #"^Exports/[0-9]{8}-[0-9]{6}Z-(table|report|candidates|backup)-[a-f0-9]{10}$"#,
                             options: .regularExpression) != nil else { return }
        let directory = library.appendingPathComponent(relative, isDirectory:true)
        guard directory.resolvingSymlinksInPath().path == directory.standardizedFileURL.path,
              manager.fileExists(atPath: directory.path) else { return }
        NSWorkspace.shared.open(directory)
    }
}

#if CHECK_UI
// Compiled only in a separate QA application with a synthetic-only workspace.
extension Workbench {
    private func finishCheck(_ state: String) {
        let safe = state.range(of: #"^[a-z0-9_-]{1,48}$"#, options: .regularExpression) == nil ? "unexpected-error" : state
        try? safe.write(to: home.appendingPathComponent("check.txt"), atomically: true, encoding: .utf8)
        engine?.stop()
        exit(safe == "passed" ? 0 : 1)
    }

    private func saveCheck(_ name: String, _ reply: @escaping (Any?, String?) -> Void) {
        guard name.range(of: #"^[a-z0-9_-]{1,28}$"#, options: .regularExpression) != nil else {
            reply(nil,"invalid")
            return
        }
        let config = WKSnapshotConfiguration()
        config.snapshotWidth = 1280
        view.takeSnapshot(with: config) { image, _ in
            if let tiff = image?.tiffRepresentation,
               let data = NSBitmapImageRep(data: tiff)?.representation(using: .png, properties: [:]) {
                try? data.write(to: self.home.appendingPathComponent(name + ".png"))
            }
            reply("saved", nil)
        }
    }

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        guard let url = Bundle.main.url(forResource:"native-check", withExtension:"js"),
              let script = try? String(contentsOf:url,encoding:.utf8) else {
            finishCheck("missing-script")
            return
        }
        view.callAsyncJavaScript(script, arguments: [:], in: nil, in: .page) { result in
            switch result {
            case .success(let value): self.finishCheck(value as? String ?? "invalid-result")
            case .failure: self.finishCheck("script-error")
            }
        }
    }
}
#endif

MainActor.assumeIsolated {
    let application = NSApplication.shared
    let delegate = Workbench()
    application.delegate = delegate
    withExtendedLifetime(delegate) { application.run() }
}

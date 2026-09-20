import Cocoa
import WebKit
import UserNotifications

let REMINDER_ID = "armarium.reading.hour"

// Serves the bundled index.html over a stable custom-scheme origin so
// localStorage persists reliably (file:// origins are "null" and unreliable).
final class SchemeHandler: NSObject, WKURLSchemeHandler {
    let html: Data
    init(html: Data) { self.html = html }
    func webView(_ webView: WKWebView, start task: WKURLSchemeTask) {
        guard let url = task.request.url else { return }
        let resp = URLResponse(url: url, mimeType: "text/html",
                               expectedContentLength: html.count, textEncodingName: "utf-8")
        task.didReceive(resp)
        task.didReceive(html)
        task.didFinish()
    }
    func webView(_ webView: WKWebView, stop task: WKURLSchemeTask) {}
}

final class AppDelegate: NSObject, NSApplicationDelegate, WKNavigationDelegate,
                          WKUIDelegate, WKScriptMessageHandler, UNUserNotificationCenterDelegate {
    var window: NSWindow!
    var webView: WKWebView!

    func applicationDidFinishLaunching(_ note: Notification) {
        NSApp.setActivationPolicy(.regular)

        guard let htmlURL = Bundle.main.url(forResource: "index", withExtension: "html"),
              let data = try? Data(contentsOf: htmlURL) else {
            NSApp.terminate(nil); return
        }

        let cfg = WKWebViewConfiguration()
        cfg.setURLSchemeHandler(SchemeHandler(html: data), forURLScheme: "armariumapp")
        let ucc = WKUserContentController()
        ucc.add(self, name: "armarium")
        cfg.userContentController = ucc
        cfg.websiteDataStore = .default() // persistent storage

        let rect = NSRect(x: 0, y: 0, width: 960, height: 900)
        webView = WKWebView(frame: rect, configuration: cfg)
        webView.navigationDelegate = self
        webView.uiDelegate = self
        if #available(macOS 12.0, *) {
            webView.underPageBackgroundColor = NSColor(calibratedRed: 0.937, green: 0.894, blue: 0.804, alpha: 1)
        }

        window = NSWindow(contentRect: rect,
            styleMask: [.titled, .closable, .miniaturizable, .resizable, .fullSizeContentView],
            backing: .buffered, defer: false)
        window.title = "Armarium"
        window.titleVisibility = .hidden
        window.titlebarAppearsTransparent = true
        window.isMovableByWindowBackground = false
        window.backgroundColor = NSColor(calibratedRed: 0.937, green: 0.894, blue: 0.804, alpha: 1)
        window.minSize = NSSize(width: 560, height: 620)
        window.contentView = webView
        window.setFrameAutosaveName("ArmariumMainWindow")
        if window.frame.width < 100 { window.setContentSize(NSSize(width: 960, height: 900)) }
        window.center()
        window.isReleasedWhenClosed = false
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)

        buildMenu()

        if let u = URL(string: "armariumapp://home/index.html") {
            webView.load(URLRequest(url: u))
        }

        let center = UNUserNotificationCenter.current()
        center.delegate = self
        center.requestAuthorization(options: [.alert, .sound]) { _, _ in }
    }

    // Minimal menu so ⌘Q / ⌘W / copy-paste in the form fields behave normally.
    func buildMenu() {
        let main = NSMenu()

        let appItem = NSMenuItem()
        let appMenu = NSMenu()
        appMenu.addItem(withTitle: "About Armarium", action: #selector(NSApplication.orderFrontStandardAboutPanel(_:)), keyEquivalent: "")
        appMenu.addItem(.separator())
        appMenu.addItem(withTitle: "Hide Armarium", action: #selector(NSApplication.hide(_:)), keyEquivalent: "h")
        appMenu.addItem(withTitle: "Quit Armarium", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        appItem.submenu = appMenu
        main.addItem(appItem)

        let editItem = NSMenuItem()
        let editMenu = NSMenu(title: "Edit")
        editMenu.addItem(withTitle: "Undo", action: Selector(("undo:")), keyEquivalent: "z")
        editMenu.addItem(withTitle: "Redo", action: Selector(("redo:")), keyEquivalent: "Z")
        editMenu.addItem(.separator())
        editMenu.addItem(withTitle: "Cut", action: #selector(NSText.cut(_:)), keyEquivalent: "x")
        editMenu.addItem(withTitle: "Copy", action: #selector(NSText.copy(_:)), keyEquivalent: "c")
        editMenu.addItem(withTitle: "Paste", action: #selector(NSText.paste(_:)), keyEquivalent: "v")
        editMenu.addItem(withTitle: "Select All", action: #selector(NSText.selectAll(_:)), keyEquivalent: "a")
        editItem.submenu = editMenu
        main.addItem(editItem)

        let winItem = NSMenuItem()
        let winMenu = NSMenu(title: "Window")
        winMenu.addItem(withTitle: "Minimize", action: #selector(NSWindow.performMiniaturize(_:)), keyEquivalent: "m")
        winMenu.addItem(withTitle: "Close", action: #selector(NSWindow.performClose(_:)), keyEquivalent: "w")
        winItem.submenu = winMenu
        main.addItem(winItem)

        NSApp.mainMenu = main
        NSApp.windowsMenu = winMenu
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ s: NSApplication) -> Bool { true }

    func applicationShouldHandleReopen(_ s: NSApplication, hasVisibleWindows flag: Bool) -> Bool {
        if !flag { window.makeKeyAndOrderFront(nil) }
        return true
    }

    // Real web links open in the default browser, never inside the app.
    func webView(_ wv: WKWebView, decidePolicyFor action: WKNavigationAction,
                 decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        if let url = action.request.url, let scheme = url.scheme,
           scheme == "http" || scheme == "https" {
            NSWorkspace.shared.open(url)
            decisionHandler(.cancel); return
        }
        decisionHandler(.allow)
    }

    func webView(_ wv: WKWebView, createWebViewWith cfg: WKWebViewConfiguration,
                 for action: WKNavigationAction, windowFeatures: WKWindowFeatures) -> WKWebView? {
        if let url = action.request.url { NSWorkspace.shared.open(url) }
        return nil
    }

    // Native save panel for the catalogue export (a download in a WKWebView goes nowhere useful).
    func webView(_ wv: WKWebView, runOpenPanelWith params: WKOpenPanelParameters,
                 initiatedByFrame frame: WKFrameInfo,
                 completionHandler: @escaping ([URL]?) -> Void) {
        let p = NSOpenPanel()
        p.allowsMultipleSelection = false
        p.canChooseDirectories = false
        p.allowedFileTypes = ["json"]
        p.begin { r in completionHandler(r == .OK ? p.urls : nil) }
    }

    func userContentController(_ ucc: WKUserContentController, didReceive msg: WKScriptMessage) {
        guard let body = msg.body as? [String: Any], let type = body["type"] as? String else { return }
        switch type {
        case "open":
            if let s = body["url"] as? String, let u = URL(string: s) { NSWorkspace.shared.open(u) }
        case "export":
            if let json = body["json"] as? String, let name = body["name"] as? String {
                saveExport(json: json, suggested: name)
            }
        case "setReminder":
            scheduleReminder(enabled: (body["enabled"] as? Bool) ?? true,
                             hour: (body["hour"] as? Int) ?? 21,
                             minute: (body["minute"] as? Int) ?? 0)
        default: break
        }
    }

    func saveExport(json: String, suggested: String) {
        let panel = NSSavePanel()
        panel.nameFieldStringValue = suggested
        panel.allowedFileTypes = ["json"]
        panel.begin { r in
            guard r == .OK, let url = panel.url else { return }
            try? json.write(to: url, atomically: true, encoding: .utf8)
        }
    }

    func scheduleReminder(enabled: Bool, hour: Int, minute: Int) {
        let center = UNUserNotificationCenter.current()
        center.removePendingNotificationRequests(withIdentifiers: [REMINDER_ID])
        guard enabled else { return }
        let lines: [(String, String)] = [
            ("The reading hour", "Tolle, lege — take up and read."),
            ("Armarium", "A few pages tonight keeps the shelf growing."),
            ("Upon the lectern", "Your open volume is waiting."),
            ("Lege, lege, relege", "Read, read, read again.")
        ]
        let pick = lines.randomElement()!
        let content = UNMutableNotificationContent()
        content.title = pick.0
        content.body = pick.1
        content.sound = .default
        var dc = DateComponents(); dc.hour = hour; dc.minute = minute
        let trig = UNCalendarNotificationTrigger(dateMatching: dc, repeats: true)
        center.add(UNNotificationRequest(identifier: REMINDER_ID, content: content, trigger: trig))
    }

    func userNotificationCenter(_ c: UNUserNotificationCenter, willPresent n: UNNotification,
                                withCompletionHandler h: @escaping (UNNotificationPresentationOptions) -> Void) {
        h([.banner, .sound])
    }
}

let app = NSApplication.shared
let delegate = AppDelegate()
app.delegate = delegate
app.run()

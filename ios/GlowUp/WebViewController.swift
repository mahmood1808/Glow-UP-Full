import UIKit
import WebKit

/// The screen: one web view showing GlowUp. Pages come from the in-app engine through the "glowup" URL
/// scheme; static files (CSS, JS, photos) come straight from the app bundle.
final class WebViewController: UIViewController, WKURLSchemeHandler, WKScriptMessageHandler,
                                WKScriptMessageHandlerWithReply, WKNavigationDelegate, WKUIDelegate {
    static let scheme = "glowup"
    static let home = URL(string: "glowup://app/")!
    static let openURL = Notification.Name("GlowUpOpenURL")

    private var webView: WKWebView!
    private var stopped = Set<ObjectIdentifier>()
    private var pendingURL: URL?
    private var darkBars = false
    private let siteDir = Bundle.main.bundleURL.appendingPathComponent("Site", isDirectory: true)

    override var preferredStatusBarStyle: UIStatusBarStyle { darkBars ? .lightContent : .darkContent }

    override func viewDidLoad() {
        super.viewDidLoad()
        view.backgroundColor = UIColor(red: 0.918, green: 0.945, blue: 0.984, alpha: 1)

        let config = WKWebViewConfiguration()
        config.setURLSchemeHandler(self, forURLScheme: WebViewController.scheme)
        let ucc = config.userContentController
        ucc.add(self, name: "glowup")
        ucc.addScriptMessageHandler(self, contentWorld: .page, name: "engine")
        if let url = Bundle.main.url(forResource: "bridge", withExtension: "js", subdirectory: "Site"),
           let js = try? String(contentsOf: url, encoding: .utf8) {
            ucc.addUserScript(WKUserScript(source: js, injectionTime: .atDocumentStart, forMainFrameOnly: true))
        }
        ucc.addUserScript(WKUserScript(source: "window.__glowSteps = \"\(Steps.shared.status())\";",
                                       injectionTime: .atDocumentStart, forMainFrameOnly: true))
        config.allowsInlineMediaPlayback = true

        webView = WKWebView(frame: view.bounds, configuration: config)
        webView.autoresizingMask = [.flexibleWidth, .flexibleHeight]
        webView.navigationDelegate = self
        webView.uiDelegate = self
        webView.allowsBackForwardNavigationGestures = true
        webView.isOpaque = false
        webView.backgroundColor = view.backgroundColor
        webView.scrollView.contentInsetAdjustmentBehavior = .never
        let refresh = UIRefreshControl()
        refresh.addTarget(self, action: #selector(pullToRefresh(_:)), for: .valueChanged)
        webView.scrollView.refreshControl = refresh
        view.addSubview(webView)

        let engine = Engine.shared
        engine.onStatus = { [weak self] text in self?.setLoading(text, failed: false) }
        engine.onError = { [weak self] text in self?.setLoading("مقدرناش نشغل التطبيق: \(text)", failed: true) }
        engine.onReady = { [weak self] in
            guard let self = self else { return }
            let target = self.pendingURL ?? WebViewController.home
            self.pendingURL = nil
            self.webView.load(URLRequest(url: target))
            // iOS shows the permission prompt only the first time; after that this just reads the answer
            Notifier.shared.ask { PhoneSync.shared.refresh() }
        }
        engine.start(in: view)
        webView.load(URLRequest(url: URL(string: "glowup://app/__loading")!))

        NotificationCenter.default.addObserver(forName: WebViewController.openURL, object: nil, queue: .main) { [weak self] note in
            guard let self = self, let path = note.object as? String,
                  let url = URL(string: "glowup://app" + (path.hasPrefix("/") ? path : "/" + path)) else { return }
            if Engine.shared.ready { self.webView.load(URLRequest(url: url)) } else { self.pendingURL = url }
        }
    }

    private func setLoading(_ text: String, failed: Bool) {
        let arg = (try? String(data: JSONSerialization.data(withJSONObject: [text]), encoding: .utf8)) ?? "[\"\"]"
        webView.evaluateJavaScript("window.setLoading && setLoading(\(arg)[0], \(failed));", completionHandler: nil)
    }

    @objc private func pullToRefresh(_ control: UIRefreshControl) {
        webView.evaluateJavaScript("window.GlowUpCanRefresh ? window.GlowUpCanRefresh() : true") { [weak self] value, _ in
            control.endRefreshing()
            if (value as? Bool) ?? true { self?.webView.reload() }
        }
    }

    // MARK: URL scheme: pages from the engine, files from the bundle
    func webView(_ webView: WKWebView, start urlSchemeTask: WKURLSchemeTask) {
        guard let url = urlSchemeTask.request.url else { return }
        let key = ObjectIdentifier(urlSchemeTask)
        let path = url.path
        if path.hasPrefix("/static/") || path == "/__loading" {
            let rel = path == "/__loading" ? "loading.html" : String(path.dropFirst())
            let file = siteDir.appendingPathComponent(rel.removingPercentEncoding ?? rel).standardizedFileURL
            DispatchQueue.global(qos: .userInitiated).async {
                let ok = file.path.hasPrefix(self.siteDir.standardizedFileURL.path)
                let data = ok ? (try? Data(contentsOf: file)) : nil
                DispatchQueue.main.async {
                    self.finish(urlSchemeTask, key: key, url: url, status: data == nil ? 404 : 200,
                                headers: ["Content-Type": Engine.mimeType(file.pathExtension),
                                          "Cache-Control": "max-age=86400"], body: data ?? Data())
                }
            }
            return
        }
        var headers = urlSchemeTask.request.allHTTPHeaderFields ?? [:]
        headers.removeValue(forKey: "Cookie")
        let query = url.query.map { "?" + $0 } ?? ""
        let isPage = urlSchemeTask.request.mainDocumentURL == url
        Engine.shared.request(method: "GET", path: (path.isEmpty ? "/" : path) + query, headers: headers, body: "",
                              follow: true) { [weak self] result in
            guard let self = self else { return }
            guard let result = result, let status = result["status"] as? Int else {
                self.finish(urlSchemeTask, key: key, url: url, status: 500, headers: ["Content-Type": "text/plain"],
                            body: Data("حصل خطأ".utf8))
                return
            }
            var fields: [String: String] = [:]
            for pair in result["headers"] as? [[String]] ?? [] where pair.count == 2 {
                if pair[0].lowercased() != "content-length" { fields[pair[0]] = pair[1] }
            }
            var body = Data(base64Encoded: result["body"] as? String ?? "") ?? Data()
            if let disposition = fields.first(where: { $0.key.lowercased() == "content-disposition" })?.value,
               disposition.lowercased().contains("attachment") {
                self.share(data: body, name: Self.fileName(disposition) ?? "glowup.txt")
                self.finish(urlSchemeTask, key: key, url: url, status: 204, headers: [:], body: Data())
                return
            }
            // the engine followed redirects: show the final address in the page's history
            if isPage, let final = result["url"] as? String, final != (path + query),
               (fields["Content-Type"] ?? "").contains("text/html"),
               var html = String(data: body, encoding: .utf8),
               let json = try? String(data: JSONSerialization.data(withJSONObject: [final]), encoding: .utf8),
               let head = html.range(of: "<head>") {
                html.insert(contentsOf: "<script>history.replaceState(null,\"\",\(json)[0])</script>", at: head.upperBound)
                body = Data(html.utf8)
            }
            self.finish(urlSchemeTask, key: key, url: url, status: status, headers: fields, body: body)
        }
    }

    func webView(_ webView: WKWebView, stop urlSchemeTask: WKURLSchemeTask) {
        stopped.insert(ObjectIdentifier(urlSchemeTask))
    }

    private func finish(_ task: WKURLSchemeTask, key: ObjectIdentifier, url: URL, status: Int,
                        headers: [String: String], body: Data) {
        guard !stopped.contains(key) else { return }
        var fields = headers
        fields["Content-Length"] = "\(body.count)"
        let response = HTTPURLResponse(url: url, statusCode: status, httpVersion: "HTTP/1.1", headerFields: fields)!
        task.didReceive(response)
        task.didReceive(body)
        task.didFinish()
    }

    // MARK: POST requests from bridge.js (with a reply)
    func userContentController(_ userContentController: WKUserContentController, didReceive message: WKScriptMessage,
                               replyHandler: @escaping (Any?, String?) -> Void) {
        guard let req = message.body as? [String: Any] else { replyHandler(nil, "bad request"); return }
        let headers = (req["headers"] as? [String: Any] ?? [:]).compactMapValues { $0 as? String }
        Engine.shared.request(method: req["method"] as? String ?? "POST", path: req["path"] as? String ?? "/",
                              headers: headers, body: req["body"] as? String ?? "",
                              follow: req["follow"] as? Bool ?? false) { result in
            guard var result = result else { replyHandler(nil, "engine"); return }
            result.removeValue(forKey: "changed")
            result.removeValue(forKey: "removed")
            replyHandler(result, nil)
            Notifier.shared.replan(after: 3)
        }
    }

    // MARK: native API (window.AndroidApp in bridge.js)
    func userContentController(_ userContentController: WKUserContentController, didReceive message: WKScriptMessage) {
        guard let body = message.body as? [String: Any], let type = body["type"] as? String else { return }
        switch type {
        case "haptic":
            Haptics.play(body["kind"] as? String ?? "tick")
        case "theme":
            darkBars = body["dark"] as? Bool ?? false
            if let color = UIColor(hex: body["color"] as? String ?? "") {
                view.backgroundColor = color
                webView.backgroundColor = color
            }
            setNeedsStatusBarAppearanceUpdate()
        case "steps":
            // every page repeats the switch's state; only a change does something
            let on = body["on"] as? Bool ?? false
            if on != Steps.shared.enabled || (on && Steps.shared.status() == "permission") {
                Steps.shared.enabled = on
                if on { Steps.shared.ask { [weak self] in self?.pushStepStatus() } } else { pushStepStatus() }
            }
        case "askSteps":
            Steps.shared.ask { [weak self] in self?.pushStepStatus() }
        case "saveFile":
            share(data: Data((body["text"] as? String ?? "").utf8), name: body["name"] as? String ?? "glowup.txt")
        case "saveFileB64":
            share(data: Data(base64Encoded: body["data"] as? String ?? "") ?? Data(), name: body["name"] as? String ?? "glowup.txt")
        case "testNotify":
            Notifier.shared.ask { Notifier.shared.test() }
        case "askNotify":
            Notifier.shared.ask { }
        case "replan":
            Notifier.shared.replan(after: 1)
        case "retryEngine":
            setLoading("بنجهز التطبيق", failed: false)
            Engine.shared.restart()
        case "toast":
            Haptics.play("reject")
        default:
            break
        }
    }

    private func pushStepStatus() {
        webView.evaluateJavaScript("window.__glowSetSteps && __glowSetSteps(\"\(Steps.shared.status())\")", completionHandler: nil)
        Steps.shared.sync { }
    }

    private func share(data: Data, name: String) {
        let safe = name.replacingOccurrences(of: "/", with: "-")
        let file = FileManager.default.temporaryDirectory.appendingPathComponent(safe)
        do { try data.write(to: file, options: .atomic) } catch { return }
        let sheet = UIActivityViewController(activityItems: [file], applicationActivities: nil)
        sheet.popoverPresentationController?.sourceView = view
        sheet.popoverPresentationController?.sourceRect = CGRect(x: view.bounds.midX, y: view.bounds.maxY - 80, width: 1, height: 1)
        present(sheet, animated: true)
    }

    private static func fileName(_ disposition: String) -> String? {
        guard let range = disposition.range(of: "filename=") else { return nil }
        return disposition[range.upperBound...].trimmingCharacters(in: CharacterSet(charactersIn: "\"; "))
    }

    // MARK: navigation: other sites open in Safari
    func webView(_ webView: WKWebView, decidePolicyFor navigationAction: WKNavigationAction,
                 decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        guard let url = navigationAction.request.url, let scheme = url.scheme?.lowercased() else {
            decisionHandler(.cancel); return
        }
        if scheme == WebViewController.scheme || scheme == "about" || scheme == "blob" || scheme == "data" {
            decisionHandler(.allow)
        } else {
            UIApplication.shared.open(url)
            decisionHandler(.cancel)
        }
    }

    func webView(_ webView: WKWebView, createWebViewWith configuration: WKWebViewConfiguration,
                 for navigationAction: WKNavigationAction, windowFeatures: WKWindowFeatures) -> WKWebView? {
        if let url = navigationAction.request.url {
            if url.scheme == WebViewController.scheme { webView.load(URLRequest(url: url)) } else { UIApplication.shared.open(url) }
        }
        return nil
    }

    // window.confirm / alert from pages (the app mostly uses its own dialogs)
    func webView(_ webView: WKWebView, runJavaScriptConfirmPanelWithMessage message: String,
                 initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping (Bool) -> Void) {
        let alert = UIAlertController(title: nil, message: message, preferredStyle: .alert)
        alert.addAction(UIAlertAction(title: "لأ", style: .cancel) { _ in completionHandler(false) })
        alert.addAction(UIAlertAction(title: "أيوه", style: .default) { _ in completionHandler(true) })
        present(alert, animated: true)
    }

    func webView(_ webView: WKWebView, runJavaScriptAlertPanelWithMessage message: String,
                 initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping () -> Void) {
        let alert = UIAlertController(title: nil, message: message, preferredStyle: .alert)
        alert.addAction(UIAlertAction(title: "تمام", style: .default) { _ in completionHandler() })
        present(alert, animated: true)
    }

    func webViewWebContentProcessDidTerminate(_ webView: WKWebView) {
        webView.reload()
    }
}

enum Haptics {
    static func play(_ kind: String) {
        switch kind {
        case "confirm": UINotificationFeedbackGenerator().notificationOccurred(.success)
        case "reject": UINotificationFeedbackGenerator().notificationOccurred(.error)
        case "select": UISelectionFeedbackGenerator().selectionChanged()
        default: UIImpactFeedbackGenerator(style: .light).impactOccurred()
        }
    }
}

extension UIColor {
    convenience init?(hex: String) {
        var s = hex.trimmingCharacters(in: .whitespacesAndNewlines)
        if s.hasPrefix("#") { s.removeFirst() }
        guard s.count == 6, let v = UInt32(s, radix: 16) else { return nil }
        self.init(red: CGFloat((v >> 16) & 0xff) / 255, green: CGFloat((v >> 8) & 0xff) / 255,
                  blue: CGFloat(v & 0xff) / 255, alpha: 1)
    }
}

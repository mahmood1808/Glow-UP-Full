import UIKit
import WebKit

/// Python (Pyodide) + GlowUp running in a hidden web view. There is no network server: page requests are
/// passed in with callAsyncJavaScript and the result comes back as a dictionary. Every file the Python side
/// writes (database, settings) is copied to the app's storage after each call, so nothing is lost.
final class Engine: NSObject, WKScriptMessageHandler, WKURLSchemeHandler, WKNavigationDelegate {
    static let shared = Engine()
    static let scheme = "glowup-engine"

    private(set) var webView: WKWebView!
    private(set) var ready = false
    private var waiting: [() -> Void] = []
    private var stopped = Set<ObjectIdentifier>()
    var onStatus: ((String) -> Void)?
    var onReady: (() -> Void)?
    var onError: ((String) -> Void)?

    let dataDir: URL = {
        let base = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0]
        let dir = base.appendingPathComponent("GlowUpData", isDirectory: true)
        try? FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        return dir.resolvingSymlinksInPath()
    }()
    private let engineDir = Bundle.main.bundleURL.appendingPathComponent("Engine", isDirectory: true)

    func start(in view: UIView) {
        guard webView == nil else { return }
        let config = WKWebViewConfiguration()
        config.setURLSchemeHandler(self, forURLScheme: Engine.scheme)
        config.userContentController.add(self, name: "engine")
        webView = WKWebView(frame: CGRect(x: 0, y: 0, width: 2, height: 2), configuration: config)
        webView.navigationDelegate = self
        webView.alpha = 0.01
        webView.isUserInteractionEnabled = false
        view.insertSubview(webView, at: 0)
        load()
    }

    func restart() {
        ready = false
        load()
    }

    private func load() {
        webView.load(URLRequest(url: URL(string: "\(Engine.scheme)://local/engine.html")!))
    }

    func whenReady(_ block: @escaping () -> Void) {
        if ready { block() } else { waiting.append(block) }
    }

    /// Call one of the engine's JavaScript functions (glowupHandle, glowupPlan, ...) with a dictionary.
    func call(_ function: String, _ args: [String: Any], completion: @escaping ([String: Any]?) -> Void) {
        whenReady { [weak self] in
            guard let self = self else { return }
            self.webView.callAsyncJavaScript("return await \(function)(args);", arguments: ["args": args],
                                             in: nil, in: .page) { result in
                switch result {
                case .success(let value):
                    let dict = value as? [String: Any]
                    if let dict = dict { self.persist(dict) }
                    completion(dict)
                case .failure(let error):
                    NSLog("GlowUp engine call \(function) failed: \(error)")
                    completion(nil)
                }
            }
        }
    }

    /// One page request.
    func request(method: String, path: String, headers: [String: String], body: String, follow: Bool,
                 completion: @escaping ([String: Any]?) -> Void) {
        call("glowupHandle", ["method": method, "path": path, "headers": headers, "body": body, "follow": follow],
             completion: completion)
    }

    // MARK: saving the Python side's files
    private func persist(_ result: [String: Any]) {
        let fm = FileManager.default
        if let changed = result["changed"] as? [[Any]] {
            for item in changed {
                guard item.count == 2, let rel = item[0] as? String, let b64 = item[1] as? String,
                      let data = Data(base64Encoded: b64), let url = safeURL(rel) else { continue }
                try? fm.createDirectory(at: url.deletingLastPathComponent(), withIntermediateDirectories: true)
                try? data.write(to: url, options: .atomic)
            }
        }
        if let removed = result["removed"] as? [String] {
            for rel in removed { if let url = safeURL(rel) { try? fm.removeItem(at: url) } }
        }
    }

    private func safeURL(_ rel: String) -> URL? {
        let url = dataDir.appendingPathComponent(rel).standardizedFileURL
        return url.path.hasPrefix(dataDir.path + "/") ? url : nil
    }

    private func savedFiles() -> [String] {
        let base = dataDir
        guard let walker = FileManager.default.enumerator(at: base, includingPropertiesForKeys: [.isRegularFileKey]) else { return [] }
        var out: [String] = []
        for case let url as URL in walker {
            if (try? url.resourceValues(forKeys: [.isRegularFileKey]))?.isRegularFile == true {
                let path = url.resolvingSymlinksInPath().path
                if path.hasPrefix(base.path + "/") { out.append(String(path.dropFirst(base.path.count + 1))) }
            }
        }
        return out
    }

    // MARK: messages from engine.js
    func userContentController(_ userContentController: WKUserContentController, didReceive message: WKScriptMessage) {
        guard let body = message.body as? [String: Any], let type = body["type"] as? String else { return }
        let text = body["text"] as? String ?? ""
        switch type {
        case "status":
            onStatus?(text)
        case "ready":
            ready = true
            let blocks = waiting
            waiting.removeAll()
            onReady?()
            blocks.forEach { $0() }
        case "error":
            NSLog("GlowUp engine error: \(text)")
            onError?(text)
        default:
            NSLog("GlowUp engine: \(text)")
        }
    }

    // MARK: files for the engine page (Pyodide, wheels, GlowUp code, saved data)
    func webView(_ webView: WKWebView, start urlSchemeTask: WKURLSchemeTask) {
        guard let url = urlSchemeTask.request.url else { return }
        let path = url.path.removingPercentEncoding ?? url.path
        let key = ObjectIdentifier(urlSchemeTask)
        DispatchQueue.global(qos: .userInitiated).async {
            var data: Data?
            var mime = "application/octet-stream"
            if path == "/__data__/index.json" {
                data = try? JSONSerialization.data(withJSONObject: self.savedFiles())
                mime = "application/json"
            } else if path.hasPrefix("/__data__/") {
                if let file = self.safeURL(String(path.dropFirst("/__data__/".count))) { data = try? Data(contentsOf: file) }
            } else {
                let file = self.engineDir.appendingPathComponent(String(path.dropFirst())).standardizedFileURL
                if file.path.hasPrefix(self.engineDir.standardizedFileURL.path) {
                    data = try? Data(contentsOf: file)
                    mime = Engine.mimeType(file.pathExtension)
                }
            }
            DispatchQueue.main.async {
                guard !self.stopped.contains(key) else { return }
                let status = data == nil ? 404 : 200
                let body = data ?? Data()
                let response = HTTPURLResponse(url: url, statusCode: status, httpVersion: "HTTP/1.1",
                                               headerFields: ["Content-Type": mime, "Content-Length": "\(body.count)",
                                                              "Access-Control-Allow-Origin": "*"])!
                urlSchemeTask.didReceive(response)
                urlSchemeTask.didReceive(body)
                urlSchemeTask.didFinish()
            }
        }
    }

    func webView(_ webView: WKWebView, stop urlSchemeTask: WKURLSchemeTask) {
        stopped.insert(ObjectIdentifier(urlSchemeTask))
    }

    func webViewWebContentProcessDidTerminate(_ webView: WKWebView) {
        NSLog("GlowUp engine process ended, starting again")
        restart()
    }

    static func mimeType(_ ext: String) -> String {
        switch ext.lowercased() {
        case "html": return "text/html; charset=utf-8"
        case "js", "mjs": return "text/javascript; charset=utf-8"
        case "json": return "application/json"
        case "wasm": return "application/wasm"
        case "css": return "text/css; charset=utf-8"
        case "svg": return "image/svg+xml"
        case "png": return "image/png"
        case "jpg", "jpeg": return "image/jpeg"
        case "webp": return "image/webp"
        case "gif": return "image/gif"
        case "ico": return "image/x-icon"
        case "woff2": return "font/woff2"
        case "woff": return "font/woff"
        case "ttf": return "font/ttf"
        case "zip", "whl": return "application/zip"
        case "txt": return "text/plain; charset=utf-8"
        default: return "application/octet-stream"
        }
    }
}

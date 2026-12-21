import Foundation
import UserNotifications

/// Smart notifications. Android asks GlowUp "anything to say now?" every 15 minutes; iOS doesn't let an app
/// wake up like that, so we ask GlowUp for the plan of the next 24 hours (same rules, windows, quiet hours,
/// gap and daily cap) and schedule it with iOS. The plan is made again whenever the user changes something.
final class Notifier: NSObject, UNUserNotificationCenterDelegate {
    static let shared = Notifier()
    private let center = UNUserNotificationCenter.current()
    private let plannedKey = "glowup.notify.planned"     // id -> [day, key, at]
    private let pendingKey = "glowup.notify.actions"     // [[name, when]]
    private var work: DispatchWorkItem?

    func setup() {
        center.delegate = self
        let water = UNNotificationAction(identifier: "water_add", title: "شربت كوباية", options: [])
        center.setNotificationCategories([
            UNNotificationCategory(identifier: "water", actions: [water], intentIdentifiers: [], options: [])
        ])
    }

    func ask(_ done: @escaping () -> Void) {
        center.requestAuthorization(options: [.alert, .sound, .badge]) { _, _ in
            DispatchQueue.main.async(execute: done)
        }
    }

    static func iso(_ date: Date) -> String {
        let f = DateFormatter()
        f.calendar = Calendar(identifier: .gregorian)
        f.locale = Locale(identifier: "en_US_POSIX")
        f.dateFormat = "yyyy-MM-dd'T'HH:mm:ss"
        return f.string(from: date)
    }

    static func date(_ iso: String) -> Date? {
        let f = DateFormatter()
        f.calendar = Calendar(identifier: .gregorian)
        f.locale = Locale(identifier: "en_US_POSIX")
        f.dateFormat = "yyyy-MM-dd'T'HH:mm:ss"
        return f.date(from: iso)
    }

    /// Plan again in a moment (several changes in a row make one plan).
    func replan(after seconds: Double) {
        work?.cancel()
        let item = DispatchWorkItem { [weak self] in self?.plan() }
        work = item
        DispatchQueue.main.asyncAfter(deadline: .now() + seconds, execute: item)
    }

    private func plan() {
        center.getNotificationSettings { settings in
            guard settings.authorizationStatus == .authorized || settings.authorizationStatus == .provisional else { return }
            DispatchQueue.main.async { self.planNow() }
        }
    }

    private func planNow() {
        let now = Date()
        let planned = UserDefaults.standard.dictionary(forKey: plannedKey) as? [String: [String]] ?? [:]
        // the ones whose time already passed were shown: GlowUp must not plan them again today
        let shown = planned.values.filter { $0.count == 3 && (Notifier.date($0[2]) ?? now) <= now }
        let shownJSON = (try? String(data: JSONSerialization.data(withJSONObject: shown), encoding: .utf8)) ?? "[]"
        Engine.shared.call("glowupPlan", ["now": Notifier.iso(now), "shown": shownJSON]) { [weak self] result in
            guard let self = self, let items = result?["items"] as? [[String: Any]] else { return }
            let old = Array(planned.keys)
            self.center.removePendingNotificationRequests(withIdentifiers: old)
            var next: [String: [String]] = [:]
            for item in items.prefix(40) {
                guard let day = item["day"] as? String, let key = item["key"] as? String,
                      let at = item["at"] as? String, let when = Notifier.date(at), when > now else { continue }
                let id = "glowup.\(day).\(key)"
                let content = self.content(item)
                let parts = Calendar.current.dateComponents([.year, .month, .day, .hour, .minute], from: when)
                let trigger = UNCalendarNotificationTrigger(dateMatching: parts, repeats: false)
                self.center.add(UNNotificationRequest(identifier: id, content: content, trigger: trigger))
                next[id] = [day, key, at]
            }
            UserDefaults.standard.set(next, forKey: self.plannedKey)
        }
    }

    private func content(_ item: [String: Any]) -> UNMutableNotificationContent {
        let c = UNMutableNotificationContent()
        c.title = item["title"] as? String ?? "GlowUp"
        c.body = item["body"] as? String ?? ""
        c.sound = .default
        c.threadIdentifier = item["cat"] as? String ?? "glowup"
        c.userInfo = ["url": item["url"] as? String ?? "/dashboard"]
        let actions = item["actions"] as? [[String: Any]] ?? []
        if actions.contains(where: { ($0["id"] as? String) == "water_add" }) { c.categoryIdentifier = "water" }
        return c
    }

    /// The "try it" button on the notifications page.
    func test() {
        Engine.shared.call("glowupPreview", ["now": Notifier.iso(Date())]) { [weak self] item in
            guard let self = self else { return }
            let c = self.content(item ?? ["title": "GlowUp", "body": "الإشعارات شغالة."])
            let trigger = UNTimeIntervalNotificationTrigger(timeInterval: 2, repeats: false)
            self.center.add(UNNotificationRequest(identifier: "glowup.test", content: c, trigger: trigger))
        }
    }

    /// Buttons pressed on notifications while the app was closed run when GlowUp is ready.
    func runPendingActions(_ done: @escaping () -> Void) {
        let pending = UserDefaults.standard.array(forKey: pendingKey) as? [[String]] ?? []
        UserDefaults.standard.removeObject(forKey: pendingKey)
        guard !pending.isEmpty else { done(); return }
        let group = DispatchGroup()
        for p in pending where p.count == 2 {
            group.enter()
            Engine.shared.call("glowupAction", ["name": p[0], "when": p[1]]) { _ in group.leave() }
        }
        group.notify(queue: .main, execute: done)
    }

    // MARK: UNUserNotificationCenterDelegate
    func userNotificationCenter(_ center: UNUserNotificationCenter, willPresent notification: UNNotification,
                                withCompletionHandler completionHandler: @escaping (UNNotificationPresentationOptions) -> Void) {
        completionHandler([.banner, .list, .sound])
    }

    func userNotificationCenter(_ center: UNUserNotificationCenter, didReceive response: UNNotificationResponse,
                                withCompletionHandler completionHandler: @escaping () -> Void) {
        if response.actionIdentifier == "water_add" {
            var pending = UserDefaults.standard.array(forKey: pendingKey) as? [[String]] ?? []
            pending.append(["water_add", Notifier.iso(Date())])
            UserDefaults.standard.set(pending, forKey: pendingKey)
            if Engine.shared.ready { runPendingActions { self.replan(after: 0) } }
        } else if response.actionIdentifier == UNNotificationDefaultActionIdentifier {
            let url = response.notification.request.content.userInfo["url"] as? String ?? "/dashboard"
            DispatchQueue.main.async {
                NotificationCenter.default.post(name: WebViewController.openURL, object: url)
            }
        }
        completionHandler()
    }
}

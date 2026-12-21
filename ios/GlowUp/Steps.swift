import CoreMotion
import Foundation

/// Steps from the iPhone's motion chip. iOS keeps the last 7 days, so nothing has to run in the background:
/// every time the app opens we read the days and hand them to GlowUp (phone_steps.json, like on Android).
final class Steps {
    static let shared = Steps()
    private let pedometer = CMPedometer()
    private let key = "glowup.steps.on"

    var enabled: Bool {
        get { UserDefaults.standard.bool(forKey: key) }
        set { UserDefaults.standard.set(newValue, forKey: key) }
    }

    /// Same words the pages use on Android: ok / off / nosensor / permission.
    func status() -> String {
        guard CMPedometer.isStepCountingAvailable() else { return "nosensor" }
        switch CMPedometer.authorizationStatus() {
        case .denied, .restricted: return "permission"
        case .notDetermined: return enabled ? "permission" : "off"
        default: return enabled ? "ok" : "off"
        }
    }

    /// Asking for today's steps shows the "Motion & Fitness" permission prompt the first time.
    func ask(_ done: @escaping () -> Void) {
        guard CMPedometer.isStepCountingAvailable() else { DispatchQueue.main.async(execute: done); return }
        let start = Calendar.current.startOfDay(for: Date())
        pedometer.queryPedometerData(from: start, to: Date()) { _, _ in
            DispatchQueue.main.async(execute: done)
        }
    }

    func sync(_ done: @escaping () -> Void) {
        guard enabled, CMPedometer.isStepCountingAvailable(),
              CMPedometer.authorizationStatus() == .authorized else { DispatchQueue.main.async(execute: done); return }
        let cal = Calendar.current
        let today = cal.startOfDay(for: Date())
        let fmt = DateFormatter()
        fmt.calendar = Calendar(identifier: .gregorian)
        fmt.locale = Locale(identifier: "en_US_POSIX")
        fmt.dateFormat = "yyyy-MM-dd"
        var days: [String: Int] = [:]
        let group = DispatchGroup()
        let lock = NSLock()
        for back in 0..<7 {
            guard let start = cal.date(byAdding: .day, value: -back, to: today),
                  let end = cal.date(byAdding: .day, value: 1, to: start) else { continue }
            group.enter()
            pedometer.queryPedometerData(from: start, to: min(end, Date())) { data, _ in
                if let steps = data?.numberOfSteps.intValue {
                    lock.lock(); days[fmt.string(from: start)] = steps; lock.unlock()
                }
                group.leave()
            }
        }
        group.notify(queue: .main) {
            guard !days.isEmpty, let json = try? JSONSerialization.data(withJSONObject: days),
                  let text = String(data: json, encoding: .utf8) else { done(); return }
            Engine.shared.call("glowupSetSteps", ["json": text]) { _ in done() }
        }
    }
}

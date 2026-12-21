import UIKit

@main
final class AppDelegate: UIResponder, UIApplicationDelegate {
    var window: UIWindow?

    func application(_ application: UIApplication,
                     didFinishLaunchingWithOptions launchOptions: [UIApplication.LaunchOptionsKey: Any]?) -> Bool {
        Notifier.shared.setup()
        let window = UIWindow(frame: UIScreen.main.bounds)
        window.rootViewController = WebViewController()
        window.makeKeyAndVisible()
        self.window = window
        return true
    }

    func applicationDidBecomeActive(_ application: UIApplication) {
        PhoneSync.shared.refresh()
    }

    func applicationWillResignActive(_ application: UIApplication) {
        Notifier.shared.replan(after: 0)
    }
}

/// Things that keep the Python side up to date with the phone: steps, notification buttons pressed while the
/// app was closed, and the notification plan.
final class PhoneSync {
    static let shared = PhoneSync()
    private var timer: Timer?

    func refresh() {
        Engine.shared.whenReady {
            Steps.shared.sync {
                Notifier.shared.runPendingActions {
                    Notifier.shared.replan(after: 0)
                }
            }
        }
        if timer == nil {
            timer = Timer.scheduledTimer(withTimeInterval: 300, repeats: true) { _ in
                guard UIApplication.shared.applicationState == .active else { return }
                Steps.shared.sync { }
            }
        }
    }
}

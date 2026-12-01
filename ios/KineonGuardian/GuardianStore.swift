// Kineon Guardian's state: which server, the guardian's account, the linked patient, and the live view polled every
// 5 s while the app is open (GET /v2/patients/{pid}/live). Each new emergency and each "all clear" is notified once
// (TremorKit GuardianWatch, GuardianText). Android port: a ViewModel with the same fields and functions.
// shortcut: the token is kept in UserDefaults; move it to the Keychain before real patients.
import BackgroundTasks
import Foundation
import Observation
import TremorKit
import UserNotifications

@MainActor @Observable
final class GuardianStore {
    enum Step { case server, account, link, ready }

    static let pollSeconds = 5.0
    nonisolated static let refreshTask = "com.kineon.guardian.refresh"

    private let defaults = UserDefaults.standard

    var serverText: String {
        didSet { defaults.set(serverText, forKey: "server"); if oldValue != serverText { serverOK = nil } }
    }
    private(set) var serverOK: Bool?
    private(set) var token: String?
    private(set) var account: ServerAccount?
    private(set) var patientId: String?
    /// What the guardian calls the patient, and the patient's phone number for the Call button. Kept on this iPhone.
    var patientName: String { didSet { defaults.set(patientName, forKey: "patientName") } }
    var patientPhone: String { didSet { defaults.set(patientPhone, forKey: "patientPhone") } }
    private(set) var live: GuardianLive?
    /// History: the last 6 hours of watch readings, 14 days of daily totals, and past emergencies (newest first).
    private(set) var readings: [TimelinePoint] = []
    private(set) var daily: DailySummary?
    private(set) var history: [Emergency] = []
    @ObservationIgnored private var historyAt: Date?
    private(set) var updatedAt: Date?
    /// The last poll failed: the screen says so instead of showing old data as current.
    private(set) var offline = false
    var error: String?
    private var watch: GuardianWatch

    init() {
        serverText = defaults.string(forKey: "server") ?? "http://192.168.1.10:8000"
        token = defaults.string(forKey: "token")
        patientId = defaults.string(forKey: "patientId")
        patientName = defaults.string(forKey: "patientName") ?? ""
        patientPhone = defaults.string(forKey: "patientPhone") ?? ""
        watch = defaults.data(forKey: "watch").flatMap { try? JSONDecoder().decode(GuardianWatch.self, from: $0) } ?? GuardianWatch()
        if token != nil { serverOK = true }
    }

    var api: APIClient? { SetupInput.serverURL(serverText).map { APIClient(baseURL: $0) } }
    var name: String { patientName.trimmingCharacters(in: .whitespaces).isEmpty ? (patientId ?? "your patient") : patientName }

    var step: Step {
        if token == nil { return serverOK == true ? .account : .server }
        return patientId == nil ? .link : .ready
    }

    // MARK: Connect

    func checkServer() async {
        guard let api else { serverOK = false; error = "Enter the full address, for example http://192.168.1.10:8000"; return }
        do {
            try await api.checkReachable()
            serverOK = true; error = nil
        } catch {
            serverOK = false
            self.error = "No Kineon server answered at \(serverText). Check the address, and that this iPhone is on the same Wi-Fi."
        }
    }

    func signIn(email: String, password: String, create: Bool) async {
        guard let api else { return }
        let email = email.trimmingCharacters(in: .whitespaces)
        do {
            let s = create ? try await api.register(RegisterRequest(email: email, password: password, role: .guardian))
                           : try await api.login(email: email, password: password)
            guard s.account.role == .guardian else {
                error = "That is a \(s.account.role.rawValue) account. Sign in with a guardian account, or create one."
                return
            }
            keep(token: s.token, s.account)
        } catch {
            self.error = message(error)
        }
    }

    func link(code: String) async {
        guard let api, let token else { return }
        do {
            keep(token: token, try await api.linkPatient(token: token, code: code.trimmingCharacters(in: .whitespaces)))
            if let pid = account?.patients.last { choose(pid) }
            await requestNotifications()
        } catch {
            self.error = message(error)
        }
    }

    func refreshAccount() async {
        guard let api, let token else { return }
        do { keep(token: token, try await api.me(token: token)) } catch { handle(error) }
    }

    func signOut() async {
        if let api, let token { try? await api.logout(token: token) }
        token = nil; account = nil; live = nil; patientId = nil; error = nil
        readings = []; daily = nil; history = []; historyAt = nil
        defaults.removeObject(forKey: "token"); defaults.removeObject(forKey: "patientId")
    }

    private func keep(token: String, _ a: ServerAccount) {
        self.token = token
        account = a
        defaults.set(token, forKey: "token")
        error = nil
        if let pid = patientId, a.patients.contains(pid) { return }
        choose(a.patients.first)
    }

    private func choose(_ pid: String?) {
        if pid != patientId { live = nil; readings = []; daily = nil; history = []; historyAt = nil }
        patientId = pid
        defaults.set(pid, forKey: "patientId")
    }

    // MARK: Watch

    /// One poll of the live view; notifies each new emergency and each all-clear once.
    func poll() async {
        guard let api, let token, let pid = patientId else { return }
        do {
            let l = try await api.guardianLive(token: token, patientId: pid)
            guard self.token == token, patientId == pid else { return }
            live = l
            updatedAt = .now
            offline = false
            let events = watch.events(in: l)
            for event in events { post(event) }
            defaults.set(try? JSONEncoder().encode(watch), forKey: "watch")
            await loadHistory(force: !events.isEmpty)
        } catch {
            offline = true
            handle(error)
        }
    }

    /// Refreshes the history, at most every 30 s unless forced. A failure keeps what was shown.
    func loadHistory(force: Bool = false) async {
        guard let api, let token, let pid = patientId else { return }
        guard force || Date().timeIntervalSince(historyAt ?? .distantPast) >= 30 else { return }
        historyAt = .now
        if let r = try? await api.readings(token: token, patientId: pid, hours: 6) { readings = r }
        if let d = try? await api.daily(token: token, patientId: pid, days: 14) { daily = d }
        if let h = try? await api.emergencies(token: token, patientId: pid) { history = h }
    }

    /// The guardian's answer after checking on the patient: "confirmed" or "false_alarm".
    func answer(_ verdict: String, note: String? = nil) async -> Bool {
        guard let api, let token, let e = live?.emergency, e.state == .open else { return false }
        do {
            _ = try await api.answerEmergency(token: token, emergencyId: e.id, EmergencyAnswer(verdict: verdict, note: note))
            await poll()
            return true
        } catch {
            self.error = message(error)
            return false
        }
    }

    // MARK: Notifications

    func requestNotifications() async {
        _ = try? await UNUserNotificationCenter.current().requestAuthorization(options: [.alert, .sound, .badge])
    }

    private func post(_ event: GuardianEvent) {
        let (title, body) = GuardianText.notification(event, patientName: name)
        let c = UNMutableNotificationContent()
        c.title = title
        c.body = body
        c.sound = .default
        let id: String = switch event {
        case let .emergencyStarted(e): "emergency-\(e.id)"
        case let .allClear(e): "clear-\(e.id)"
        }
        UNUserNotificationCenter.current().add(UNNotificationRequest(identifier: id, content: c, trigger: nil))
    }

    /// Asks iOS for a check in the background. iOS decides when (often 15 minutes or more), so while waiting for an
    /// emergency, keep the app open. Instant alerts with the app closed need Apple push (the paid developer program).
    nonisolated static func scheduleRefresh() {
        let request = BGAppRefreshTaskRequest(identifier: refreshTask)
        request.earliestBeginDate = Date(timeIntervalSinceNow: 15 * 60)
        try? BGTaskScheduler.shared.submit(request)
    }

    // MARK: Errors

    private func handle(_ e: Error) {
        if case APIError.http(401, _) = e { Task { await signOut() }; error = "Your session ended. Sign in again."; return }
        if case APIError.http(403, _) = e { error = "This account is no longer linked to \(name)."; return }
        error = message(e)
    }

    private func message(_ e: Error) -> String {
        if case let APIError.http(status, body) = e {
            if let data = body.data(using: .utf8),
               let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
               let detail = obj["detail"] as? String { return detail }
            return "The server answered \(status)."
        }
        return "Cannot reach the Kineon server."
    }
}

/// Shows notifications as banners while the app is open too.
final class NotificationPresenter: NSObject, UNUserNotificationCenterDelegate, Sendable {
    static let shared = NotificationPresenter()

    func userNotificationCenter(_ center: UNUserNotificationCenter,
                                willPresent notification: UNNotification) async -> UNNotificationPresentationOptions {
        [.banner, .sound, .list]
    }
}

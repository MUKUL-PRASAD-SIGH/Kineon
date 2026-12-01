// Sign-in to the Kineon server (backend /v2/auth), separate from the local demo account used for onboarding.
// A patient signs in to invite guardians; a guardian signs in to link patients and answer tremor alerts.
// While the guardian's alert card is on screen it refreshes every 30 s and posts a local notification for each new
// alert. Push from the server (APNs) needs the paid Apple Developer Program; without it, this in-app check works.
// Twin of android ServerSession.kt.
// shortcut: the token is kept in UserDefaults; move it to the Keychain before real patients.
import Foundation
import Observation
import TremorKit
import UserNotifications

@MainActor @Observable
final class ServerSession {
    private(set) var token: String? = UserDefaults.standard.string(forKey: "serverToken")
    private(set) var account: ServerAccount?
    private(set) var alerts: [TremorAlert] = []
    private(set) var status: MonitorStatus?
    private(set) var daily: DailySummary?
    /// A clinical replay into this patient (a real patient's recording): screens must say so while it shows.
    private(set) var replay: ClinicalReplay?
    /// Doctors the patient shares with now (the patient's own, or the guardian's chosen patient's).
    private(set) var doctors: [DoctorShare] = []
    private(set) var patientId: String? = UserDefaults.standard.string(forKey: "guardianPatient")
    // Guardian: the linked patient's latest live phone window and daily trends (enabled per pairing on the server).
    private(set) var liveReading: LivePhoneReading?
    private(set) var liveTrends: [LivePhoneDay]?
    /// nil: not checked yet; false: sharing is not enabled for this pairing (403/404).
    private(set) var liveReadingAccess: Bool?
    private(set) var liveReadingError = false
    @ObservationIgnored private var lastTrendCheck: Date?
    var error: String?
    @ObservationIgnored private var notified = Set(UserDefaults.standard.stringArray(forKey: "notifiedAlerts") ?? [])

    var signedIn: Bool { token != nil }

    private func message(_ e: Error) -> String {
        if case let APIError.http(status, body) = e {
            if let data = body.data(using: .utf8),
               let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
               let detail = obj["detail"] as? String { return detail }
            return "The server answered \(status)."
        }
        return "Cannot reach the Kineon server."
    }

    private func attempt<T>(_ api: APIClient?, _ block: (APIClient) async throws -> T) async -> T? {
        guard let api else { error = "Set the server address in Account first."; return nil }
        do {
            let value = try await block(api)
            error = nil
            return value
        } catch {
            if case APIError.http(401, _) = error, token != nil { signOutLocally() }
            self.error = message(error)
            return nil
        }
    }

    private func keep(_ t: String, _ a: ServerAccount) {
        token = t
        account = a
        UserDefaults.standard.set(t, forKey: "serverToken")
        if patientId == nil || !(a.patients.contains(patientId ?? "")) { choosePatient(a.patients.first) }
    }

    func signIn(email: String, password: String, api: APIClient?) async {
        if let s = await attempt(api, { try await $0.login(email: email.trimmingCharacters(in: .whitespaces), password: password) }) {
            keep(s.token, s.account)
        }
    }

    func register(email: String, password: String, role: AccountRole, patientId: String?, api: APIClient?) async {
        let r = RegisterRequest(email: email.trimmingCharacters(in: .whitespaces), password: password, role: role, patientId: patientId)
        if let s = await attempt(api, { try await $0.register(r) }) { keep(s.token, s.account) }
    }

    func loadAccount(api: APIClient?) async {
        guard let t = token else { return }
        if let a = await attempt(api, { try await $0.me(token: t) }) { keep(t, a) }
    }

    func signOut(api: APIClient?) async {
        if let t = token, let api { try? await api.logout(token: t) }
        signOutLocally()
    }

    private func signOutLocally() {
        token = nil; account = nil; alerts = []; status = nil; daily = nil; replay = nil; doctors = []
        clearLiveReading()
        UserDefaults.standard.removeObject(forKey: "serverToken")
    }

    func choosePatient(_ id: String?) {
        if patientId != id { clearLiveReading() }
        patientId = id
        UserDefaults.standard.set(id, forKey: "guardianPatient")
    }

    // Patient side
    func invite(api: APIClient?) async -> GuardianInvite? {
        guard let t = token, let pid = account?.patientId else { return nil }
        return await attempt(api, { try await $0.inviteGuardian(token: t, patientId: pid) })
    }

    // Guardian side
    func link(code: String, api: APIClient?) async -> Bool {
        guard let t = token else { return false }
        guard let a = await attempt(api, { try await $0.linkPatient(token: t, code: code.trimmingCharacters(in: .whitespaces)) }) else {
            return false
        }
        keep(t, a)
        choosePatient(a.patients.last)
        return true
    }

    /// Patient: consent to share with a doctor. Returns the one-time code to give them.
    func inviteDoctor(accessDays: Int, shareRecord: Bool, api: APIClient?) async -> DoctorInvite? {
        guard let t = token, let pid = account?.patientId else { return nil }
        return await attempt(api, {
            try await $0.inviteDoctor(token: t, patientId: pid, DoctorInviteRequest(accessDays: accessDays, shareRecord: shareRecord))
        })
    }

    func loadDoctors(api: APIClient?) async {
        guard let t = token, let account else { return }
        guard let pid = account.role == .patient ? account.patientId : patientId else { return }
        if let d = await attempt(api, { try await $0.doctors(token: t, patientId: pid) }) { doctors = d }
    }

    func stopSharing(doctorId: String, api: APIClient?) async {
        guard let t = token, let pid = account?.patientId else { return }
        guard await attempt(api, { try await $0.stopSharing(token: t, patientId: pid, doctorId: doctorId) }) != nil else { return }
        await loadDoctors(api: api)
    }

    /// Daily totals: a patient sees their own days, a guardian the linked patient's.
    func loadDaily(api: APIClient?, days: Int = 14) async {
        guard let t = token, let account else { return }
        guard let pid = account.role == .patient ? account.patientId : patientId else { return }
        if let d = await attempt(api, { try await $0.daily(token: t, patientId: pid, days: days) }) { daily = d }
        await loadReplay(api: api, patientId: pid)
    }

    /// Errors here never hide other cards: an older server without the route just shows no banner.
    private func loadReplay(api: APIClient?, patientId pid: String) async {
        guard let t = token, let api else { return }
        replay = (try? await api.clinicalReplay(token: t, patientId: pid)) ?? nil
    }

    func refreshAlerts(api: APIClient?) async {
        guard let t = token, let pid = patientId else { return }
        guard let list = await attempt(api, { try await $0.alerts(token: t, patientId: pid) }) else { return }
        alerts = list
        status = await attempt(api, { try await $0.monitorStatus(token: t, patientId: pid) })
        await loadReplay(api: api, patientId: pid)
        await loadDoctors(api: api)
        for a in list where a.status == .open && !notified.contains(a.id) {
            await notify(a)
            notified.insert(a.id)
        }
        UserDefaults.standard.set(Array(notified), forKey: "notifiedAlerts")
    }

    func answer(_ alertId: String, _ v: AlertVerdict, api: APIClient?) async -> Bool {
        guard let t = token else { return false }
        guard await attempt(api, { try await $0.answerAlert(token: t, alertId: alertId, v) }) != nil else { return false }
        await refreshAlerts(api: api)
        return true
    }

    /// One poll of the latest live phone reading; trends are refreshed when it changes, or once a minute.
    func refreshLiveReading(api: APIClient?) async {
        guard let api, let t = token, let pid = patientId else { return }
        do {
            let reading = try await api.latestLivePhoneReading(token: t, patientId: pid)
            guard token == t, patientId == pid else { return }
            let changed = reading != liveReading
            liveReading = reading
            liveReadingAccess = true
            liveReadingError = false
            if changed || lastTrendCheck.map({ Date().timeIntervalSince($0) >= 60 }) ?? true {
                lastTrendCheck = Date()
                let trends: [LivePhoneDay]?
                do { trends = try await api.livePhoneTrends(token: t, patientId: pid) } catch APIError.notFound { trends = nil }
                if token == t, patientId == pid { liveTrends = trends }
            }
        } catch {
            guard token == t, patientId == pid else { return }
            switch error {
            case APIError.http(401, _): signOutLocally()
            case APIError.notFound, APIError.http(403, _):
                clearLiveReading()
                liveReadingAccess = false
            default: liveReadingError = true
            }
        }
    }

    /// Synthetic preview days for the demo pairing; empty when the server has none for this patient.
    func illustrativeLiveTrends(_ pid: String, api: APIClient?) async -> [LivePhoneDay] {
        guard let api, let t = token else { return [] }
        let days = (try? await api.livePhoneTrends(token: t, patientId: pid, illustrative: true)) ?? []
        return token == t ? days : []
    }

    private func clearLiveReading() {
        liveReading = nil; liveTrends = nil; lastTrendCheck = nil; liveReadingAccess = nil; liveReadingError = false
    }

    func requestNotificationPermission() async {
        _ = try? await UNUserNotificationCenter.current().requestAuthorization(options: [.alert, .sound])
    }

    private func notify(_ a: TremorAlert) async {
        let content = UNMutableNotificationContent()
        content.title = "Kineon alert"
        content.body = "Tremor-like movement has lasted a while. Open Kineon to answer."
        content.sound = .default
        try? await UNUserNotificationCenter.current().add(UNNotificationRequest(identifier: a.id, content: content, trigger: nil))
    }
}

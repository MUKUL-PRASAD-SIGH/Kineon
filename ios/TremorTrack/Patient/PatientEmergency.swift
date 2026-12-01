// The patient's side of guardian emergencies (docs/guardian-app.md): while the app is open and signed in to the
// server, check for an open emergency every 10 s, tell the patient once when one opens, let them call it a false
// alarm so their guardians stand down, and share the phone's location if they chose to (every 60 s, every 15 s
// during an emergency). The backend shows the location to guardians only while an emergency is open.
// shortcut: "When In Use" location only, so nothing is shared while the app is closed.
import CoreLocation
import Foundation
import Observation
import TremorKit

@MainActor @Observable
final class PatientEmergency: NSObject, CLLocationManagerDelegate {
    static let pollSeconds = 10.0
    static let locationEvery = 60.0
    static let locationEveryDuringEmergency = 15.0

    var shareLocation = UserDefaults.standard.bool(forKey: "shareLocation") {
        didSet {
            UserDefaults.standard.set(shareLocation, forKey: "shareLocation")
            if shareLocation { manager.requestWhenInUseAuthorization() }
        }
    }
    /// The patient's open emergency, if any.
    private(set) var open: Emergency?
    private(set) var locationDenied = false
    private(set) var lastShared: Date?

    @ObservationIgnored private let manager = CLLocationManager()
    @ObservationIgnored private var told = Set(UserDefaults.standard.stringArray(forKey: "toldEmergencies") ?? [])
    @ObservationIgnored private var target: (token: String, patientId: String, api: APIClient)?

    override init() {
        super.init()
        manager.delegate = self
        manager.desiredAccuracy = kCLLocationAccuracyNearestTenMeters
    }

    /// Runs while the patient's screens are open.
    func run(session: ServerSession, api: @escaping @MainActor () -> APIClient?) async {
        while !Task.isCancelled {
            await tick(session: session, api: api())
            try? await Task.sleep(for: .seconds(Self.pollSeconds))
        }
    }

    func tick(session: ServerSession, api: APIClient?) async {
        guard let api, let token = session.token, let account = session.account, account.role == .patient,
              let pid = account.patientId else { open = nil; return }
        if let list = try? await api.emergencies(token: token, patientId: pid) {
            open = list.first { $0.state == .open }
            if let e = open, told.insert(e.id).inserted {
                UserDefaults.standard.set(Array(told), forKey: "toldEmergencies")
                Alerts.shared.post(id: "emergency-\(e.id)",
                                   title: (e.simulated ? "SIMULATED · " : "") + "Kineon alerted your guardian",
                                   body: "Tremor-like movement since \(GuardianText.time(e.startedAt)). Not tremor? "
                                       + "Open Kineon and tap False alarm so they don't worry.")
            }
        }
        let every = open == nil ? Self.locationEvery : Self.locationEveryDuringEmergency
        if shareLocation, !locationDenied, Date().timeIntervalSince(lastShared ?? .distantPast) >= every {
            target = (token, pid, api)
            manager.requestLocation()
        }
    }

    /// The patient says it was not tremor. Their guardians see "All clear" on their next check (within 5 s).
    func falseAlarm(reason: String?, session: ServerSession, api: APIClient?) async -> Bool {
        guard let api, let token = session.token, let e = open else { return false }
        do {
            _ = try await api.falseAlarm(token: token, emergencyId: e.id, reason: reason)
            open = nil
            return true
        } catch {
            return false
        }
    }

    private func send(_ location: PatientLocation) async {
        guard let t = target else { return }
        if (try? await t.api.shareLocation(token: t.token, patientId: t.patientId, location)) != nil { lastShared = .now }
    }

    nonisolated func locationManager(_ manager: CLLocationManager, didUpdateLocations locations: [CLLocation]) {
        guard let l = locations.last else { return }
        let location = PatientLocation(latitude: l.coordinate.latitude, longitude: l.coordinate.longitude,
                                       accuracyM: l.horizontalAccuracy >= 0 ? l.horizontalAccuracy : nil, at: l.timestamp)
        Task { @MainActor in await self.send(location) }
    }

    nonisolated func locationManager(_ manager: CLLocationManager, didFailWithError error: Error) {}

    nonisolated func locationManagerDidChangeAuthorization(_ manager: CLLocationManager) {
        let status = manager.authorizationStatus
        Task { @MainActor in self.locationDenied = status == .denied || status == .restricted }
    }
}

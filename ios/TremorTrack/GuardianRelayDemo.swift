// Debug-only illustrative Guardian relay (docs/control-plane.md), twin of android GuardianRelayDemo.kt. When
// Documents/guardian-relay-demo.json holds a patient or guardian endpoint from reference_clients/android_relay.py,
// the app opens a WebSocket to the control plane while it is in the foreground in that role. A patient sends the fixed
// demo sample when a live-recording window completes; a guardian saves the time it arrived and sends a receipt.
// No reading data goes into a frame. Release builds ignore the file.
import Foundation
import Observation
import TremorKit

@MainActor @Observable
final class GuardianRelayDemo {
    static var configURL: URL { URL.documentsDirectory.appending(path: "guardian-relay-demo.json") }

    private(set) var status = "Disconnected"
    private(set) var receivedAt: Date?

    @ObservationIgnored private let endpoint: GuardianRelayFixture.Endpoint?
    @ObservationIgnored private var session: URLSession?
    @ObservationIgnored private var socket: URLSessionWebSocketTask?
    @ObservationIgnored private var retry: Task<Void, Never>?
    @ObservationIgnored private var foreground = false
    @ObservationIgnored private var role: String?
    @ObservationIgnored private var connected = false
    @ObservationIgnored private var sending: UUID?

    private var receiptKey: String { "relayFixtureReceipt:\(endpoint?.grantId ?? "")" }

    init(configURL: URL = GuardianRelayDemo.configURL) {
        #if DEBUG
        endpoint = (try? Data(contentsOf: configURL))
            .flatMap { try? JSONDecoder().decode(GuardianRelayFixture.Endpoint.self, from: $0) }
            .flatMap { try? $0.validated() }
        #else
        endpoint = nil
        #endif
        if let saved = UserDefaults.standard.string(forKey: receiptKey)?.split(separator: "|").last {
            receivedAt = ISO8601DateFormatter().date(from: String(saved))
        }
    }

    func visible(for role: String) -> Bool { endpoint?.role == role }

    func setActive(foreground: Bool, role: String?) {
        guard self.foreground != foreground || self.role != role else { return }
        self.foreground = foreground
        self.role = role
        retry?.cancel()
        socket?.cancel(with: .goingAway, reason: nil)
        socket = nil
        connected = false
        sending = nil
        status = "Disconnected"
        connect()
    }

    /// Patient: one fixed sample per completed live-recording window, if the last one has been answered.
    func sendSample() {
        guard let endpoint, role == "patient", connected, sending == nil, let socket, let grant = try? endpoint.grant() else { return }
        let id = UUID()
        sending = id
        socket.send(.data(GuardianRelayFixture.measurement(grant: grant, message: id))) { [weak self] error in
            guard error != nil else { return }
            Task { @MainActor in if self?.sending == id { self?.sending = nil } }
        }
    }

    private func connect() {
        guard let endpoint, foreground, role == endpoint.role, let request = try? endpoint.request() else { return }
        if session == nil { session = RelayTrust.session(for: endpoint) }
        guard let session else { return }
        status = "Connecting…"
        let task = session.webSocketTask(with: request)
        socket = task
        task.resume()
        // URLSessionWebSocketTask has no "open" event; a ping that comes back means the relay accepted the socket.
        task.sendPing { [weak self] error in
            Task { @MainActor in
                guard let self, self.socket === task else { return }
                if let error { self.disconnected(task, error) } else { self.connected = true; self.status = "Connected" }
            }
        }
        listen(task)
    }

    private func listen(_ task: URLSessionWebSocketTask) {
        task.receive { [weak self] result in
            Task { @MainActor in
                guard let self, self.socket === task else { return }
                switch result {
                case let .failure(error): self.disconnected(task, error)
                case let .success(message):
                    self.handle(message, on: task)
                    self.listen(task)
                }
            }
        }
    }

    private func handle(_ message: URLSessionWebSocketTask.Message, on task: URLSessionWebSocketTask) {
        guard let endpoint, let grant = try? endpoint.grant() else { return }
        switch message {
        case let .data(frame):
            guard endpoint.role == "guardian", let id = GuardianRelayFixture.receivedMeasurement(frame, grant: grant) else { return }
            let previous = UserDefaults.standard.string(forKey: receiptKey)?.split(separator: "|").first.map(String.init)
            if previous != id.uuidString {
                let now = Date()
                UserDefaults.standard.set("\(id.uuidString)|\(ISO8601DateFormatter().string(from: now))", forKey: receiptKey)
                receivedAt = now
            }
            task.send(.data(GuardianRelayFixture.receipt(grant: grant, message: id))) { _ in }
        case let .string(text):
            guard let obj = try? JSONSerialization.jsonObject(with: Data(text.utf8)) as? [String: Any],
                  let outcome = obj["status"] as? String else { return }
            let id = obj["message_id"] as? String
            if endpoint.role == "guardian", outcome == "receipt_recorded" {
                status = "Receipt recorded"
            } else if let id, id.lowercased() == sending?.uuidString.lowercased() {
                sending = nil
                status = switch outcome {
                case "forwarded": "Sample forwarded"
                case "recipient_unavailable": "Guardian is offline"
                case "backpressure": "Relay busy. The next window can send a new sample."
                default: "Sample delivery failed"
                }
            }
        @unknown default: break
        }
    }

    private func disconnected(_ task: URLSessionWebSocketTask, _ error: Error) {
        guard socket === task else { return }
        socket = nil
        connected = false
        sending = nil
        let http = (task.response as? HTTPURLResponse)?.statusCode
        let refused = [401, 403].contains(http) || [4401, 4403].contains(task.closeCode.rawValue)
        status = refused ? "Relay credentials or grant no longer valid" : "Disconnected"
        guard !refused else { return }
        retry = Task { [weak self] in
            try? await Task.sleep(for: .seconds(3))
            guard !Task.isCancelled else { return }
            self?.connect()
        }
    }
}

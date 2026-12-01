// Same vectors as Android GuardianRelayFixtureTest.kt, so both apps put identical bytes on the wire. The live test
// runs against a control plane when TREMORKIT_RELAY_TEST_DIR holds patient-relay.json and guardian-relay.json from
// reference_clients/android_relay.py (docs/control-plane.md).
import CryptoKit
import Foundation
import Testing
@testable import TremorKit

private let grant = UUID(uuidString: "11111111-2222-3333-4444-555555555555")!
private let message = UUID(uuidString: "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee")!
private func hex(_ d: Data) -> String { d.map { String(format: "%02x", $0) }.joined() }

@Test func relayMeasurementMatchesAllowlistAndReceiptLayout() {
    let frame = GuardianRelayFixture.measurement(grant: grant, message: message)
    #expect(hex(frame.prefix(33)) == "0211111111222233334444555555555555aaaaaaaabbbbccccddddeeeeeeeeeeee")
    #expect(hex(Data(SHA256.hash(data: frame.dropFirst(33)))) == "bd04a73c5baef9e0e288b9f444c7637b70f7ad465ca47e771c42d6c1117f3d9f")
    #expect(GuardianRelayFixture.receivedMeasurement(frame, grant: grant) == message)
    #expect(hex(GuardianRelayFixture.receipt(grant: grant, message: message))
            == "0411111111222233334444555555555555aaaaaaaabbbbccccddddeeeeeeeeeeee")
}

@Test func relayRejectsWrongGrantTruncationAndTampering() {
    let frame = GuardianRelayFixture.measurement(grant: grant, message: message)
    var altered = frame
    altered[altered.count - 1] = 0
    #expect(GuardianRelayFixture.receivedMeasurement(frame, grant: message) == nil)
    #expect(GuardianRelayFixture.receivedMeasurement(frame.prefix(33), grant: grant) == nil)
    #expect(GuardianRelayFixture.receivedMeasurement(altered, grant: grant) == nil)
    #expect(GuardianRelayFixture.receivedMeasurement(frame.dropFirst(5), grant: grant) == nil)
}

@Test func relayRequestKeepsCredentialsOnTheConfiguredSecureHost() throws {
    func endpoint(_ url: String) -> GuardianRelayFixture.Endpoint {
        .init(role: "patient", url: url, token: "token", deviceId: "device", credential: "credential", grantId: grant.uuidString)
    }
    let r = try endpoint("https://relay.example.com:8443").request()
    #expect(r.url?.absoluteString == "wss://relay.example.com:8443/v1/relay")
    #expect(r.value(forHTTPHeaderField: "Authorization") == "Bearer token")
    #expect(r.value(forHTTPHeaderField: "X-Kineon-Device") == "device")
    #expect(r.value(forHTTPHeaderField: "X-Kineon-Device-Credential") == "credential")
    #expect(throws: GuardianRelayFixture.ConfigError.insecureURL) { try endpoint("http://10.42.0.1:8000").request() }
    #expect(throws: GuardianRelayFixture.ConfigError.credentialsInURL) { try endpoint("https://user@relay.example.com").request() }
    #expect(try endpoint("http://127.0.0.1:8001").request().url?.absoluteString == "ws://127.0.0.1:8001/v1/relay")
    #expect(throws: GuardianRelayFixture.ConfigError.badRole) {
        try GuardianRelayFixture.Endpoint(role: "hospital", url: "https://a.b", token: "t", deviceId: "d",
                                          credential: "c", grantId: grant.uuidString).validated()
    }
}

@Test func relayEndpointDecodesTheProvisioningFile() throws {
    let json = #"{"role":"guardian","url":"https://10.0.0.2:8443","token":"t","device_id":"d","credential":"c","grant_id":"11111111-2222-3333-4444-555555555555","ca_certificate":null}"#
    let e = try JSONDecoder().decode(GuardianRelayFixture.Endpoint.self, from: Data(json.utf8)).validated()
    let g = try e.grant()
    #expect(e.role == "guardian" && g == grant && e.anchor() == nil)
}

private let relayDir = ProcessInfo.processInfo.environment["TREMORKIT_RELAY_TEST_DIR"]

@Test(.enabled(if: relayDir != nil, "set TREMORKIT_RELAY_TEST_DIR to run against a control plane"))
func relayExchangesMeasurementAndReceiptWithTheControlPlane() async throws {
    func endpoint(_ role: String) throws -> GuardianRelayFixture.Endpoint {
        try JSONDecoder().decode(GuardianRelayFixture.Endpoint.self,
                                 from: Data(contentsOf: URL(filePath: relayDir!).appending(path: "\(role)-relay.json"))).validated()
    }
    let patient = try endpoint("patient"), guardian = try endpoint("guardian")
    let pg = try patient.grant(), gg = try guardian.grant()
    #expect(pg == gg)
    let gs = RelayTrust.session(for: guardian), ps = RelayTrust.session(for: patient)
    let recipient = gs.webSocketTask(with: try guardian.request()), sender = ps.webSocketTask(with: try patient.request())
    recipient.resume()
    sender.resume()
    defer { recipient.cancel(with: .normalClosure, reason: nil); sender.cancel(with: .normalClosure, reason: nil) }
    try await Task.sleep(for: .milliseconds(500))  // both sockets registered with the relay

    let id = UUID()
    try await sender.send(.data(GuardianRelayFixture.measurement(grant: try patient.grant(), message: id)))
    guard case let .string(ack) = try await sender.receive() else { Issue.record("expected a JSON status"); return }
    #expect(ack.contains("\"forwarded\""))
    guard case let .data(frame) = try await recipient.receive() else { Issue.record("expected a frame"); return }
    #expect(GuardianRelayFixture.receivedMeasurement(frame, grant: try guardian.grant()) == id)
    try await recipient.send(.data(GuardianRelayFixture.receipt(grant: try guardian.grant(), message: id)))
    guard case let .string(receipt) = try await recipient.receive() else { Issue.record("expected a JSON status"); return }
    #expect(receipt.contains("\"receipt_recorded\""))
}

// Wire adapter for the control plane's illustrative Guardian relay (docs/control-plane.md). Twin of Android
// GuardianRelayFixture.kt. The relay only accepts one allowlisted, pre-encrypted demo envelope: no reading data from
// the phone ever goes into a frame.
// Frame: kind byte, grant UUID (16 bytes, network order), message UUID (16 bytes), envelope. Kind 2 is a processed
// measurement, kind 4 a receipt (no body).
import Foundation
import Security

public enum GuardianRelayFixture {
    static let measurementKind: UInt8 = 2
    static let receiptKind: UInt8 = 4
    static let headerSize = 33
    static let envelope = Data(
        "gAAAAAAAAAAAz-G48JFYo1B93EfPm5c9pMCYo7s-gnNKXDj9HC3mQHe2tITpgKagZemx8UK3FLhkqdPCUxuySQCjVQ6o2T7vztyT92rbIRO90IhxtbitApCv2kkZvyuOCdMzQGQzk8xm".utf8)

    /// The public score inside the fixed fixture.
    public static let sampleScore = 1.25

    public static func measurement(grant: UUID, message: UUID) -> Data {
        header(measurementKind, grant, message) + envelope
    }

    public static func receipt(grant: UUID, message: UUID) -> Data { header(receiptKind, grant, message) }

    /// The message id of a fixture measurement for this grant, or nil for anything else.
    public static func receivedMeasurement(_ data: Data, grant: UUID) -> UUID? {
        let d = Data(data)  // index from 0
        guard d.count == headerSize + envelope.count, d[0] == measurementKind,
              d.subdata(in: headerSize..<d.count) == envelope,
              uuid(d.subdata(in: 1..<17)) == grant else { return nil }
        return uuid(d.subdata(in: 17..<33))
    }

    static func header(_ kind: UInt8, _ grant: UUID, _ message: UUID) -> Data {
        var d = Data([kind])
        d.append(bytes(grant))
        d.append(bytes(message))
        return d
    }

    static func bytes(_ u: UUID) -> Data { withUnsafeBytes(of: u.uuid) { Data($0) } }

    static func uuid(_ d: Data) -> UUID? {
        guard d.count == 16 else { return nil }
        var t: uuid_t = (0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0)
        withUnsafeMutableBytes(of: &t) { $0.copyBytes(from: d) }
        return UUID(uuid: t)
    }

    public enum ConfigError: Error, Equatable { case insecureURL, credentialsInURL, badURL, badGrant, badRole }

    /// One device's relay configuration, from reference_clients/android_relay.py (patient-relay.json or
    /// guardian-relay.json). Holds expiring credentials: keep it out of Git.
    public struct Endpoint: Codable, Equatable, Sendable {
        public var role: String
        public var url: String
        public var token: String
        public var deviceId: String
        public var credential: String
        public var grantId: String
        public var caCertificate: String?

        public init(role: String, url: String, token: String, deviceId: String, credential: String, grantId: String,
                    caCertificate: String? = nil) {
            self.role = role; self.url = url; self.token = token; self.deviceId = deviceId
            self.credential = credential; self.grantId = grantId; self.caCertificate = caCertificate
        }

        enum CodingKeys: String, CodingKey {
            case role, url, token, deviceId = "device_id", credential, grantId = "grant_id", caCertificate = "ca_certificate"
        }

        public func grant() throws -> UUID {
            guard let g = UUID(uuidString: grantId) else { throw ConfigError.badGrant }
            return g
        }

        /// Checks the file: a patient or guardian role, a grant, and a secure relay address.
        public func validated() throws -> Endpoint {
            guard role == "patient" || role == "guardian" else { throw ConfigError.badRole }
            _ = try grant()
            _ = try request()
            return self
        }

        /// The WebSocket request: HTTPS (WSS) only, except plain HTTP on loopback for local tests.
        public func request() throws -> URLRequest {
            guard var c = URLComponents(string: url), let scheme = c.scheme?.lowercased(), let host = c.host else {
                throw ConfigError.badURL
            }
            guard scheme == "https" || (scheme == "http" && ["127.0.0.1", "::1", "[::1]"].contains(host)) else {
                throw ConfigError.insecureURL
            }
            guard c.user == nil, c.password == nil else { throw ConfigError.credentialsInURL }
            c.scheme = scheme == "https" ? "wss" : "ws"
            c.path = "/v1/relay"
            c.query = nil
            c.fragment = nil
            guard let u = c.url else { throw ConfigError.badURL }
            var r = URLRequest(url: u)
            r.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization")
            r.setValue(deviceId, forHTTPHeaderField: "X-Kineon-Device")
            r.setValue(credential, forHTTPHeaderField: "X-Kineon-Device-Credential")
            return r
        }

        /// The private CA from the file, if any.
        public func anchor() -> SecCertificate? { caCertificate.flatMap(RelayTrust.certificate(pem:)) }
    }
}

/// Trusts only the configured private CA for the relay's TLS (no redirects); without a CA, the system's normal trust.
public final class RelayTrust: NSObject, URLSessionTaskDelegate, @unchecked Sendable {
    private let anchor: SecCertificate?

    public init(anchor: SecCertificate?) { self.anchor = anchor }

    public static func certificate(pem: String) -> SecCertificate? {
        let body = pem.components(separatedBy: "\n")
            .filter { !$0.hasPrefix("-----") }
            .joined()
        guard let der = Data(base64Encoded: body, options: .ignoreUnknownCharacters) else { return nil }
        return SecCertificateCreateWithData(nil, der as CFData)
    }

    public func urlSession(_ session: URLSession, didReceive challenge: URLAuthenticationChallenge,
                           completionHandler: @escaping @Sendable (URLSession.AuthChallengeDisposition, URLCredential?) -> Void) {
        guard challenge.protectionSpace.authenticationMethod == NSURLAuthenticationMethodServerTrust,
              let trust = challenge.protectionSpace.serverTrust else {
            completionHandler(.performDefaultHandling, nil)
            return
        }
        guard let anchor else {
            completionHandler(.performDefaultHandling, nil)
            return
        }
        SecTrustSetAnchorCertificates(trust, [anchor] as CFArray)
        SecTrustSetAnchorCertificatesOnly(trust, true)
        if SecTrustEvaluateWithError(trust, nil) {
            completionHandler(.useCredential, URLCredential(trust: trust))
        } else {
            completionHandler(.cancelAuthenticationChallenge, nil)
        }
    }

    public func urlSession(_ session: URLSession, task: URLSessionTask, willPerformHTTPRedirection response: HTTPURLResponse,
                           newRequest request: URLRequest, completionHandler: @escaping @Sendable (URLRequest?) -> Void) {
        completionHandler(nil)
    }

    /// A session for one endpoint's relay connection.
    public static func session(for endpoint: GuardianRelayFixture.Endpoint) -> URLSession {
        let config = URLSessionConfiguration.ephemeral
        config.timeoutIntervalForRequest = 30
        return URLSession(configuration: config, delegate: RelayTrust(anchor: endpoint.anchor()), delegateQueue: nil)
    }
}

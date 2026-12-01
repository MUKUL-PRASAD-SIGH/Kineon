// Accounts kept on this iPhone, for patients and guardians, so a person signs in with email or phone and a password
// instead of entering their details again. Each account remembers its patient ID, server and whether setup is finished; its medical details
// are stored in their own file (MedicalInfo.fileURL(for:)).
// shortcut: local only. The list lives in the Keychain (this device only) and passwords are stored as salted
// PBKDF2-SHA256 hashes. Signing in on another phone needs real accounts on the backend.
import CommonCrypto
import Foundation
import Security

struct LocalAccount: Codable, Identifiable, Equatable {
    var id: UUID
    var account: Account
    /// Lowercased email, or the phone number's digits: what the person types to sign in.
    var key: String
    var salt: Data?
    /// Nil until a password is set (accounts made before passwords existed, and Apple/Google demo sign-ins).
    var hash: Data?
    var patientId: String?
    var server: String?
    var setupDone = false
    /// Patient or guardian. Nil means patient (accounts saved before roles existed).
    var role: AppModel.Role?
    /// A guardian's details about who they look after, kept across log out.
    var guardianProfile: GuardianProfile?

    var isRole: AppModel.Role { role ?? .patient }
}

enum AccountError: LocalizedError, Equatable {
    case exists, notFound, wrongPassword, weakPassword, storage

    var errorDescription: String? {
        switch self {
        case .exists: "An account with this email or phone already exists on this iPhone. Sign in instead."
        case .notFound: "No account with this email or phone on this iPhone. Create one first."
        case .wrongPassword: "That password isn't right."
        case .weakPassword: "Use at least 8 characters for the password."
        case .storage: "Couldn't save the account on this iPhone."
        }
    }
}

enum LocalAccounts {
    static let minPassword = 8
    private static let iterations: UInt32 = 120_000
    private static let service = "com.kineon.accounts"
    private static let item = "registry"

    /// Email lowercased, phone reduced to digits, so "+91 98765 43210" and "919876543210" match.
    static func key(_ contact: String) -> String {
        let t = contact.trimmingCharacters(in: .whitespaces)
        return t.contains("@") ? t.lowercased() : t.filter(\.isNumber)
    }

    static func load() -> [LocalAccount] {
        let query: [String: Any] = [kSecClass as String: kSecClassGenericPassword, kSecAttrService as String: service,
                                    kSecAttrAccount as String: item, kSecReturnData as String: true]
        var out: CFTypeRef?
        guard SecItemCopyMatching(query as CFDictionary, &out) == errSecSuccess, let data = out as? Data else { return [] }
        return (try? JSONDecoder().decode([LocalAccount].self, from: data)) ?? []
    }

    static func save(_ accounts: [LocalAccount]) throws {
        guard let data = try? JSONEncoder().encode(accounts) else { throw AccountError.storage }
        let query: [String: Any] = [kSecClass as String: kSecClassGenericPassword, kSecAttrService as String: service,
                                    kSecAttrAccount as String: item]
        let attrs: [String: Any] = [kSecValueData as String: data,
                                    kSecAttrAccessible as String: kSecAttrAccessibleWhenUnlockedThisDeviceOnly]
        var status = SecItemUpdate(query as CFDictionary, attrs as CFDictionary)
        if status == errSecItemNotFound {
            status = SecItemAdd(query.merging(attrs) { $1 } as CFDictionary, nil)
        }
        guard status == errSecSuccess else { throw AccountError.storage }
    }

    static func makeSalt() -> Data {
        var bytes = [UInt8](repeating: 0, count: 16)
        _ = SecRandomCopyBytes(kSecRandomDefault, bytes.count, &bytes)
        return Data(bytes)
    }

    static func hash(_ password: String, salt: Data) -> Data {
        var out = [UInt8](repeating: 0, count: 32)
        let pw = Array(password.utf8)
        salt.withUnsafeBytes { s in
            _ = CCKeyDerivationPBKDF(CCPBKDFAlgorithm(kCCPBKDF2), password, pw.count,
                                     s.bindMemory(to: UInt8.self).baseAddress, salt.count,
                                     CCPseudoRandomAlgorithm(kCCPRFHmacAlgSHA256), iterations, &out, out.count)
        }
        return Data(out)
    }

    /// Compares hashes in constant time.
    static func matches(_ password: String, _ a: LocalAccount) -> Bool {
        guard let salt = a.salt, let stored = a.hash else { return false }
        let h = hash(password, salt: salt)
        return h.count == stored.count && zip(h, stored).reduce(0) { $0 | ($1.0 ^ $1.1) } == 0
    }
}

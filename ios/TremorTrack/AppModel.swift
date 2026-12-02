// The iPhone app's state: setup, the latest reading, the patient's usual level, and the upload queue.
// Watch windows are saved before upload. Scored readings stay in the phone's history and go back to the watch.
import AVFoundation
import Foundation
import CryptoKit
import Observation
import TremorKit

@MainActor @Observable
final class AppModel {
    // MARK: Setup (persisted)

    var serverText: String {
        didSet {
            defaults.set(serverText, forKey: "serverURL")
            if oldValue != serverText { loadReadingHistory(); pushToWatch(); rememberAccountState() }
        }
    }
    var patientIdText: String {
        didSet {
            defaults.set(patientIdText, forKey: "patientId")
            if oldValue != patientIdText { syncPatientRef(); loadReadingHistory(); pushToWatch(); rememberAccountState() }
        }
    }
    /// Which signed-in role the app opens on. Both can stay signed in on one iPhone.
    private(set) var activeRole: Role? { didSet { defaults.set(activeRole?.rawValue, forKey: "activeRole") } }
    /// The role whose sign-in screen is open (the landing page, or "Switch to ..."). Not saved.
    var pickedRole: Role?
    /// The code a guardian types to add this patient, made once per patient account on this iPhone.
    private(set) var patientCode: String?
    /// "system" (follow the iPhone, the default), "light" or "dark".
    var themeMode: String { didSet { defaults.set(themeMode, forKey: "themeMode") } }
    private(set) var isSetUp: Bool { didSet { defaults.set(isSetUp, forKey: "setupDone") } }
    /// The signed-in person. Demo sign-in: kept on this iPhone only, nothing is verified.
    private(set) var account: Account? {
        didSet { defaults.set(account.flatMap { try? JSONEncoder().encode($0) }, forKey: "account") }
    }

    /// A guardian (carer) signed in on this iPhone instead of a patient.
    private(set) var guardianAccount: Account? {
        didSet { defaults.set(guardianAccount.flatMap { try? JSONEncoder().encode($0) }, forKey: "guardianAccount") }
    }
    /// Who the guardian looks after. Nil until the guardian's setup is done.
    private(set) var guardianProfile: GuardianProfile? {
        didSet { defaults.set(guardianProfile.flatMap { try? JSONEncoder().encode($0) }, forKey: "guardianProfile") }
    }

    var server: URL? { SetupInput.serverURL(serverText) }
    var patientProblem: String? { SetupInput.patientIdProblem(patientIdText) }
    var patientId: String? { patientProblem == nil ? SetupInput.patientId(patientIdText) : nil }
    /// Readings are scored on this phone by Rust NeuroSense (rules, plus the tremor model for watch windows) and saved
    /// here; nothing is uploaded. Always in the Patient Demo build (twin of Android's ON_DEVICE_DEMO build); in the main
    /// app when the patient turns on "Score on this iPhone".
    var onDeviceDemo: Bool { NeuroSense.isPatientDemoBuild || (NeuroSense.isAvailable && scoreOnPhone) }
    /// Main app: score watch readings on this iPhone instead of the server. Its history is kept apart from the server's.
    /// The latest on-phone model decisions (watch windows and the Simulate page), newest first, in memory only:
    /// the Summary's Model check card when scoring here, as GET /v2/model/recent is when scoring on the server.
    private(set) var phoneDecisions: [ModelDecision] = []
    /// How the model decided the newest real reading (on this phone or on the server). The Tremor card and the
    /// watch show it next to the score, so every new window visibly changes them.
    private(set) var latestDecision: ModelDecision?

    private func noteDecision(_ d: ModelDecision) {
        guard !WatchWire.isSimulated(d.patientId), d.startedAt >= latestDecision?.startedAt ?? .distantPast else { return }
        latestDecision = d
    }
    /// The latest Simulate-page result and when it arrived. The Tremor card shows it, marked, for 2 minutes; it is
    /// never saved to the history, the trends or the baseline.
    private(set) var simulatedLatest: ScoreResult?
    private(set) var simulatedAt: Date?

    /// Diagnostics for the Simulate page: one line per event in Application Support/simulation-log.txt (last 200
    /// lines), so a run on the devices can be checked afterwards. Holds no patient data.
    func simLog(_ line: String) {
        let url = URL.applicationSupportDirectory.appending(path: "simulation-log.txt")
        var lines = ((try? String(contentsOf: url, encoding: .utf8)) ?? "").split(separator: "\n").map(String.init)
        lines.append("\(Date().ISO8601Format(.iso8601.time(includingFractionalSeconds: true))) \(line)")
        try? lines.suffix(200).joined(separator: "\n").write(to: url, atomically: true, encoding: .utf8)
    }

    /// Scores a watch window on this phone and remembers how the model decided.
    private func scoreHere(_ w: MotionWindow) async throws -> ScoreResult {
        let (result, decision) = try await NeuroSense.decide(w)
        // The watch delivers a window twice (queued and by message); keep one row per window, newest window first.
        phoneDecisions.removeAll { $0.id == decision.id }
        phoneDecisions.append(decision)
        phoneDecisions.sort { $0.startedAt > $1.startedAt }
        noteDecision(decision)
        if phoneDecisions.count > 50 { phoneDecisions.removeLast(phoneDecisions.count - 50) }
        return result
    }

    var scoreOnPhone: Bool {
        didSet {
            defaults.set(scoreOnPhone, forKey: "scoreOnPhone")
            if oldValue != scoreOnPhone { loadReadingHistory(); pushToWatch(); Task { await drainWatch() } }
        }
    }
    var api: APIClient? {
        onDeviceDemo ? nil : server.map { APIClient(baseURL: $0, patientDeviceKey: patientDeviceKey) }
    }

    /// Sign-in to the Kineon server for guardian invites and tremor alerts (ServerSession.swift).
    let serverSession = ServerSession()
    /// Guardian emergencies on the patient's side: location sharing and "false alarm" (PatientEmergency.swift).
    let emergency = PatientEmergency()
    /// The server for sign-in, guardians and emergencies. Unlike `api`, it stays set while scoring on this iPhone.
    var serverAPI: APIClient? { server.map { APIClient(baseURL: $0) } }

    /// The original medical details remain on this iPhone.
    private(set) var medical = MedicalInfo()
    /// Accounts saved on this iPhone (Keychain). See LocalAccounts.
    private var accounts = LocalAccounts.load()
    private var activating = false
    private var approvals: [DoctorApproval] = []
    private let approvalsURL = URL.applicationSupportDirectory.appending(path: "doctor-approvals.json")

    // MARK: Live state

    private(set) var latest: ScoreResult?
    private(set) var latestAt: Date?
    private(set) var latestSource: Source?
    private(set) var baseline: Baseline?
    private(set) var timeline: Timeline?
    /// Nil until the first request; then whether the last request reached the server.
    private(set) var serverReachable: Bool?
    private(set) var windowsReceived = 0
    private(set) var lastWatchWindowAt: Date?
    private(set) var outbox: Outbox
    private(set) var watchUploads = 0
    private(set) var watchStorageFailed = false

    let watch = PhoneWatchLink()
    /// Live accelerometer recording on the Tremor tab.
    let live = LiveTremor()
    /// Debug-only illustrative Guardian relay (control plane), off unless its config file is on this phone.
    let relay = GuardianRelayDemo()

    private let defaults = UserDefaults.standard
    private let patientDeviceKey: String = {
        let defaults = UserDefaults.standard
        if let key = defaults.string(forKey: "patientDeviceKey") { return key }
        let key = UUID().uuidString + UUID().uuidString
        defaults.set(key, forKey: "patientDeviceKey")
        return key
    }()
    private let outboxURL = URL.applicationSupportDirectory.appending(path: "outbox.json")
    private var draining = false
    private var drainingWatch = false
    private var strap = StrapMonitor()

    init() {
        serverText = defaults.string(forKey: "serverURL") ?? "http://192.168.1.10:8000"
        patientIdText = defaults.string(forKey: "patientId") ?? ""
        isSetUp = defaults.bool(forKey: "setupDone")
        themeMode = defaults.string(forKey: "themeMode") ?? "system"
        scoreOnPhone = defaults.bool(forKey: "scoreOnPhone")
        activeRole = defaults.string(forKey: "activeRole").flatMap(Role.init(rawValue:))
        guardianAccount = defaults.data(forKey: "guardianAccount").flatMap { try? JSONDecoder().decode(Account.self, from: $0) }
        guardianProfile = defaults.data(forKey: "guardianProfile").flatMap { try? JSONDecoder().decode(GuardianProfile.self, from: $0) }
        account = defaults.data(forKey: "account").flatMap { try? JSONDecoder().decode(Account.self, from: $0) }
        try? FileManager.default.createDirectory(at: .applicationSupportDirectory, withIntermediateDirectories: true)
        outbox = Outbox.load(from: outboxURL)
        if let data = try? Data(contentsOf: approvalsURL),
           let saved = try? JSONDecoder().decode([DoctorApproval].self, from: data) {
            approvals = saved
        }
        loadReadingHistory()
        watch.onWindow = { [weak self] w in Task { await self?.ingest(w) } }
        watch.onDose = { [weak self] d in Task { await self?.logDose(d) } }
        watch.onSimulatedWindow = { [weak self] w in Task { await self?.scoreSimulated(w) } }
        watch.onActivated = { [weak self] in self?.pushToWatch() }
        live.onWindow = { [weak self] w in
            self?.relay.sendSample()
            return await self?.ingestLive(w) ?? (nil, false)
        }
        migrateLegacyAccounts()
        medical = MedicalInfo.load(for: account?.localId)
        if account != nil, activeRole == nil { activeRole = .patient }
        syncPatientRef()
    }

    var usual: Double? { baseline?.medianScore }
    var pendingUploads: Int { outbox.count + watchUploads }

    // MARK: Setup

    struct ConnectionCheck: Equatable { let ok: Bool; let message: String }

    /// Scores one simulated window under a throwaway ID. Proves the network path and the contract end to end.
    func testConnection() async -> ConnectionCheck {
        guard let api else { return ConnectionCheck(ok: false, message: "Enter the full address, starting with http://") }
        let window = SyntheticSignal.window(patientId: "setup-check", source: .phone, tremorHz: 6, tremorAmp: 0.1)
        do {
            _ = try await api.postPhoneTest(window)
            serverReachable = true
            return ConnectionCheck(ok: true, message: "Connected to the server.")
        } catch {
            serverReachable = false
            return ConnectionCheck(ok: false, message: "Could not reach the server: \(error.localizedDescription)")
        }
    }

    func finishSetup() async {
        isSetUp = true
        rememberAccountState()
        pushToWatch()
        await Alerts.shared.requestPermission()
        await refresh()
    }

    func resetSetup() {
        isSetUp = false
        latest = nil; latestAt = nil; latestSource = nil; baseline = nil; timeline = nil
        pushToWatch()
    }

    // MARK: Account

    /// Creates a patient or guardian account on this iPhone and signs in to it. Setup comes next.
    func createAccount(role: Role = .patient, name: String, contact: String, method: Account.Method, password: String) throws {
        guard password.count >= LocalAccounts.minPassword else { throw AccountError.weakPassword }
        let key = LocalAccounts.key(contact)
        guard record(role, key: key) == nil else { throw AccountError.exists }
        let id = UUID()
        var a = Account(name: name, contact: contact, method: method)
        a.localId = id
        let salt = LocalAccounts.makeSalt()
        let r = LocalAccount(id: id, account: a, key: key, salt: salt, hash: LocalAccounts.hash(password, salt: salt), role: role)
        try store(r)
        activate(r)
    }

    private func record(_ role: Role, key: String) -> LocalAccount? {
        accounts.first { $0.key == key && $0.isRole == role }
    }

    /// Signs in with email or phone and password, restoring that account's patient ID, server, setup and medical
    /// details. An account saved before passwords existed takes the password typed now as its password.
    func signIn(role: Role = .patient, contact: String, password: String) throws {
        guard var record = record(role, key: LocalAccounts.key(contact)) else { throw AccountError.notFound }
        if record.hash == nil {
            guard password.count >= LocalAccounts.minPassword else { throw AccountError.weakPassword }
            let salt = LocalAccounts.makeSalt()
            record.salt = salt
            record.hash = LocalAccounts.hash(password, salt: salt)
            try store(record)
        } else if !LocalAccounts.matches(password, record) {
            throw AccountError.wrongPassword
        }
        activate(record)
    }

    /// Demo Apple / Google sign-in: no password; the same name and email return to the same account.
    func signInWithProvider(role: Role = .patient, _ a: Account) {
        let key = "\(a.method.rawValue):\(LocalAccounts.key(a.contact))"
        if let existing = record(role, key: key) { activate(existing); return }
        var a = a
        let id = UUID()
        a.localId = id
        let record = LocalAccount(id: id, account: a, key: key, role: role)
        try? store(record)
        activate(record)
    }

    func hasSavedAccounts(_ role: Role) -> Bool { accounts.contains { $0.isRole == role } }

    private func activate(_ r: LocalAccount) {
        pickedRole = nil
        if r.isRole == .guardian {
            guardianAccount = r.account
            guardianProfile = r.guardianProfile
            activeRole = .guardian
            return
        }
        activating = true
        defer { activating = false }
        activeRole = .patient
        account = r.account
        isSetUp = r.setupDone
        if let server = r.server { serverText = server }
        patientIdText = r.patientId ?? r.account.suggestedPatientId
        medical = MedicalInfo.load(for: r.id)
        latest = nil; latestAt = nil; latestSource = nil; baseline = nil
        syncPatientRef()
        loadReadingHistory()
        pushToWatch()
        if isSetUp { Task { await refresh() } }
    }

    private func store(_ r: LocalAccount) throws {
        var list = accounts
        if let i = list.firstIndex(where: { $0.id == r.id }) { list[i] = r } else { list.append(r) }
        try LocalAccounts.save(list)
        accounts = list
    }

    /// Saves the signed-in account's name, patient ID, server and setup state so signing in again restores them.
    private func rememberAccountState() {
        guard !activating, let a = account, let id = a.localId,
              var r = accounts.first(where: { $0.id == id }) else { return }
        r.account = a
        r.patientId = patientIdText
        r.server = serverText
        r.setupDone = isSetUp
        try? store(r)
    }

    /// Accounts from before passwords (signed in now, or in the old password-free list) become saved accounts with no
    /// password; the next sign-in sets it.
    private func migrateLegacyAccounts() {
        func key(_ a: Account) -> String {
            a.method == .email || a.method == .phone ? LocalAccounts.key(a.contact) : "\(a.method.rawValue):\(LocalAccounts.key(a.contact))"
        }
        if var a = account, a.localId == nil {
            let id = record(.patient, key: key(a))?.id ?? UUID()
            a.localId = id
            let r = LocalAccount(id: id, account: a, key: key(a), patientId: patientIdText, server: serverText, setupDone: isSetUp, role: .patient)
            if (try? store(r)) != nil {
                try? FileManager.default.moveItem(at: MedicalInfo.fileURL, to: MedicalInfo.fileURL(for: id))
                account = a
            }
        }
        if var g = guardianAccount, g.localId == nil {
            let id = record(.guardian, key: key(g))?.id ?? UUID()
            g.localId = id
            if (try? store(LocalAccount(id: id, account: g, key: key(g), role: .guardian, guardianProfile: guardianProfile))) != nil {
                guardianAccount = g
            }
        }
        struct Registered: Codable { let role: Role; let account: Account }
        if let old = defaults.data(forKey: "registry").flatMap({ try? JSONDecoder().decode([Registered].self, from: $0) }) {
            for r in old where record(r.role, key: key(r.account)) == nil {
                var a = r.account
                a.localId = UUID()
                try? store(LocalAccount(id: a.localId!, account: a, key: key(a), role: r.role))
            }
            defaults.removeObject(forKey: "registry")
        }
    }

    // MARK: Roles and guardians

    enum Role: String, Codable { case patient, guardian }

    /// Switches to a role that is already signed in, or opens its sign-in screen.
    func switchRole(_ role: Role) {
        if (role == .patient ? account : guardianAccount) != nil { pickedRole = nil; activeRole = role } else { pickedRole = role }
    }

    // Adding a patient by code. All on this iPhone. Demo only: the code is not a secret and no server is involved.
    struct PatientRef: Codable { let code: String; let key: String; let name: String; let patientId: String }

    private var patientRefs: [PatientRef] {
        defaults.data(forKey: "patientRefs").flatMap { try? JSONDecoder().decode([PatientRef].self, from: $0) } ?? []
    }

    /// Keeps this patient's code, name and patient ID current so a guardian who added them sees changes.
    private func syncPatientRef() {
        guard let a = account else { return }
        let refs = patientRefs
        var code = refs.first { $0.key == a.key }?.code
        while code == nil {
            let c = String(format: "%06d", Int.random(in: 0..<1_000_000))
            if !refs.contains(where: { $0.code == c }) { code = c }
        }
        let rest = refs.filter { $0.key != a.key }
        defaults.set(try? JSONEncoder().encode(rest + [PatientRef(code: code!, key: a.key, name: a.name, patientId: patientId ?? "")]),
                     forKey: "patientRefs")
        patientCode = code
    }

    /// The patient a guardian added, as the patient last saved their details.
    var linkedPatient: PatientRef? {
        guardianProfile?.patientCode.flatMap { c in patientRefs.first { $0.code == c } }
    }

    /// Adds the patient with this code to the guardian. False when no patient on this iPhone has it.
    func linkPatient(code: String) -> Bool {
        let c = code.trimmingCharacters(in: .whitespaces)
        guard let ref = patientRefs.first(where: { $0.code == c }) else { return false }
        var p = guardianProfile ?? GuardianProfile(patientName: ref.name)
        p.patientName = ref.name
        p.patientCode = ref.code
        saveGuardianProfile(p)
        return true
    }

    func unlinkPatient() {
        guard var p = guardianProfile else { return }
        p.patientCode = nil
        saveGuardianProfile(p)
    }

    func saveGuardianProfile(_ p: GuardianProfile) {
        guardianProfile = p
        if let id = guardianAccount?.localId, var r = accounts.first(where: { $0.id == id }) {
            r.guardianProfile = p
            try? store(r)
        }
    }

    /// Signs the guardian out. Their profile is kept with the account and comes back at the next sign-in.
    func signOutGuardian() {
        if let p = guardianProfile { saveGuardianProfile(p) }
        guardianAccount = nil
        guardianProfile = nil
        activeRole = account != nil ? .patient : nil
    }

    func rename(_ name: String) {
        let n = name.trimmingCharacters(in: .whitespaces)
        guard !n.isEmpty, var a = account else { return }
        a.name = n
        account = a
        rememberAccountState()
    }

    func saveMedical(_ m: MedicalInfo) {
        var m = m
        m.updatedAt = .now
        medical = m
        m.save(for: account?.localId)
    }

    /// Adds a contact, or replaces the one with the same id.
    func saveEmergencyContact(_ c: EmergencyContact) {
        var m = medical
        if let i = m.emergencyContacts.firstIndex(where: { $0.id == c.id }) { m.emergencyContacts[i] = c }
        else { m.emergencyContacts.append(c) }
        saveMedical(m)
    }

    func removeEmergencyContacts(_ ids: Set<UUID>) {
        var m = medical
        m.emergencyContacts.removeAll { ids.contains($0.id) }
        saveMedical(m)
    }

    /// Signs out. Everything is kept: the account's setup and medical details on this iPhone, readings on the
    /// phone and the server. Signing in again restores it; another account on this phone doesn't see it.
    func signOut() {
        rememberAccountState()
        account = nil
        patientCode = nil
        activeRole = guardianAccount != nil ? .guardian : nil
        medical = MedicalInfo()
        resetSetup()
        patientIdText = ""
    }

    // MARK: Consent

    struct DoctorApproval: Codable, Identifiable {
        var id: String { link.linkId }
        let link: APIClient.ApprovedLink
        let server: URL
        let patientId: String
        let approvedAt: Date
        var sharedRecord: Bool
    }

    var doctorApprovals: [DoctorApproval] {
        approvals.filter { $0.patientId == patientId && $0.server == server }
    }

    func approveDoctor(code: String) async throws {
        guard let api, let patientId else { throw URLError(.badURL) }
        let record = medical.isEmpty ? nil : medical.sharedRecord
        let link = try await api.approveLink(patientId: patientId, code: code, record: record)
        let approval = DoctorApproval(link: link, server: api.baseURL, patientId: patientId, approvedAt: .now, sharedRecord: record != nil)
        do {
            try saveApprovals(approvals + [approval])
        } catch {
            try? await api.revokeLink(linkId: link.linkId, patientSecret: link.patientSecret)
            throw error
        }
    }

    func updateDoctorRecord(_ approval: DoctorApproval) async throws {
        guard doctorApprovals.contains(where: { $0.id == approval.id }) else { throw URLError(.badURL) }
        try await APIClient(baseURL: approval.server)
            .updateLinkRecord(linkId: approval.id, patientSecret: approval.link.patientSecret, record: medical.sharedRecord)
        var updated = approvals
        if let i = updated.firstIndex(where: { $0.id == approval.id }) {
            updated[i].sharedRecord = true
            try saveApprovals(updated)
        }
    }

    func endDoctorAccess(_ approval: DoctorApproval) async throws {
        do {
            try await APIClient(baseURL: approval.server).revokeLink(linkId: approval.id, patientSecret: approval.link.patientSecret)
        } catch APIError.notFound {}
        try saveApprovals(approvals.filter { $0.id != approval.id })
    }

    private func saveApprovals(_ updated: [DoctorApproval]) throws {
        try JSONEncoder().encode(updated).write(to: approvalsURL, options: [.atomic, .completeFileProtectionUntilFirstUserAuthentication])
        approvals = updated
    }

    // MARK: Readings

    func ingest(_ w: MotionWindow) async {
        guard let scope = readingScope, w.patientId == scope.patientId else { return }
        lastWatchWindowAt = max(lastWatchWindowAt ?? .distantPast, w.startedAt)
        windowsReceived += 1
        do {
            try scope.save(w)
            watchUploads = scope.pending.count
            watchStorageFailed = false
        } catch {
            watchStorageFailed = true
            return
        }
        await drainWatch()
    }

    /// The watch's "Simulated tremor" demo: score the window and hand the result straight back. It never touches
    /// this patient's history, queue or alerts, and the backend keeps nothing for `WatchWire.simulatedPatientId`.
    /// When scoring on this iPhone, Rust NeuroSense scores it with the same rules and model, offline.
    func scoreSimulated(_ w: MotionWindow) async {
        guard w.patientId == WatchWire.simulatedPatientId else { simLog("ignored window for \(w.patientId)"); return }
        simLog("sim window in: started \(w.startedAt.ISO8601Format()) samples \(w.accel.count) gyro \(w.gyro?.count ?? 0) onPhone \(onDeviceDemo)")
        let r: ScoreResult
        if onDeviceDemo {
            r = (try? await scoreHere(w)) ?? ScoreResult(status: .insufficientData, reason: "scorer_unavailable")
        } else if let server {
            // Posted under this patient, so the backend opens a SIMULATED emergency for their guardians.
            var mine = w
            mine.patientId = WatchWire.simulatedPatientId(for: patientId)
            do { r = try await APIClient(baseURL: server).postWindow(mine) }
            catch { r = ScoreResult(status: .insufficientData, reason: "server_unreachable") }
        } else {
            r = ScoreResult(status: .insufficientData, reason: "server_unreachable")
        }
        simulatedLatest = r
        simulatedAt = .now
        simLog("sim scored: \(r.status.rawValue) \(r.reason ?? "-") score \(r.tremorScore.map { String($0) } ?? "-") hz \(r.dominantHz.map { String($0) } ?? "-"); decisions held \(phoneDecisions.count), sims \(phoneDecisions.filter { $0.patientId == WatchWire.simulatedPatientId }.count)")
        simLog("sim score sent to watch: \(watch.sendSimulatedScore(r))")
        await maybePlayCalmVoice(after: r)
    }

    // MARK: Calm voice (ElevenLabs, generated and cached by the server)

    /// Whether the breathing guide is playing, and a short note when it cannot (no server, no voice key).
    private(set) var calmVoicePlaying = false
    private(set) var calmVoiceNote: String?
    /// Tremor-like simulated readings in the last minute. After 3 (the backend's concern rule) the phone plays the
    /// Calm Mode breathing guide (GET /v1/calm/script), at most once in 5 minutes. Only the fixed guide is fetched;
    /// no patient data is sent. It plays on the phone: the watch keeps tapping the breathing rhythm.
    @ObservationIgnored private var simulatedTremorAt: [Date] = []
    @ObservationIgnored private var calmVoicePlayedAt: Date?
    @ObservationIgnored private var calmVoicePlayer: AVAudioPlayer?

    /// The breathing guide's language: the phone's language when it is Hindi or Kannada, else English.
    static var calmVoiceLang: Lang {
        Lang(rawValue: Locale.current.language.languageCode?.identifier ?? "en") ?? .en
    }

    /// Fetches the guide from the server (it is cached there after the first ElevenLabs request) and plays it.
    func playCalmVoice() async {
        guard !onDeviceDemo, let server else {
            calmVoiceNote = "The calm voice needs the Kineon server."
            return
        }
        do {
            let audio = try await APIClient(baseURL: server).calmScript(lang: Self.calmVoiceLang)
            let session = AVAudioSession.sharedInstance()
            try session.setCategory(.playback, mode: .spokenAudio)
            try session.setActive(true)
            let player = try AVAudioPlayer(data: audio)
            calmVoicePlayer?.stop()
            calmVoicePlayer = player
            calmVoicePlaying = player.play()
            calmVoiceNote = nil
            simLog("calm voice playing (\(Self.calmVoiceLang.rawValue)): \(calmVoicePlaying)")
            let length = player.duration
            Task { [weak self] in
                try? await Task.sleep(for: .seconds(length + 0.5))
                if let self, self.calmVoicePlayer === player { self.calmVoicePlaying = false }
            }
        } catch APIError.voiceUnavailable {
            calmVoiceNote = "The calm voice is not set up on the server. The watch still guides breathing with taps."
            simLog("calm voice not played: no voice key on the server")
        } catch {
            calmVoiceNote = "Could not play the calm voice."
            simLog("calm voice not played: \(error)")
        }
    }

    func stopCalmVoice() {
        calmVoicePlayer?.stop()
        calmVoicePlaying = false
    }

    private func maybePlayCalmVoice(after r: ScoreResult) async {
        guard !onDeviceDemo, server != nil, r.status == .ok, (r.tremorScore ?? 0) >= 10 else { return }
        let now = Date.now
        simulatedTremorAt = simulatedTremorAt.filter { now.timeIntervalSince($0) < 60 } + [now]
        guard simulatedTremorAt.count >= 3,
              now.timeIntervalSince(calmVoicePlayedAt ?? .distantPast) > 300 else { return }
        calmVoicePlayedAt = now
        await playCalmVoice()
    }

    /// A 10-second window from a live recording: scored like any other, queued if the server is down,
    /// and the history reloaded so the live reading appears in it straight away.
    func ingestLive(_ w: MotionWindow) async -> (ScoreResult?, Bool) {
        var w = w
        if let patientId { w.patientId = patientId }
        if onDeviceDemo {
            let r = (try? await scoreLocally(w)) ?? ScoreResult(status: .insufficientData, reason: "scorer_unavailable")
            return (r, false)
        }
        do {
            let r = try await post(.window(w))
            show(r, at: w.startedAt, source: .phone)
            await refreshTimeline()
            return (r, false)
        } catch {
            enqueue(.window(w))
            return (nil, true)
        }
    }

    /// Scores a 30-second phone test: on this phone in the Patient Demo build, otherwise on the server.
    func scorePhoneTest(_ w: MotionWindow) async throws -> ScoreResult {
        if onDeviceDemo { return try await scoreLocally(w) }
        guard let api else { throw URLError(.badURL) }
        let r = try await api.postPhoneTest(w)
        show(r, at: w.startedAt, source: .phone)
        Task { await refresh() }
        return r
    }

    /// Patient Demo: score with NeuroSense and add the reading to this phone's history.
    private func scoreLocally(_ w: MotionWindow) async throws -> ScoreResult {
        let scope = readingScope
        let r = try await NeuroSense.score(w)
        guard let scope, scope == readingScope, scope.patientId == w.patientId, account != nil else { return r }
        var history = timeline ?? Timeline(patientId: scope.patientId)
        history.points.removeAll { $0.at == w.startedAt }
        history.points.append(TimelinePoint(at: w.startedAt, result: r))
        history.points.sort { $0.at < $1.at }
        saveLocalHistory(history, scope)
        show(r, at: w.startedAt, source: .phone)
        return r
    }

    private func saveLocalHistory(_ history: Timeline, _ scope: ReadingScope) {
        timeline = history
        do { try scope.saveHistory(history); watchStorageFailed = false } catch { watchStorageFailed = true }
    }

    /// Posts a dose, or queues it. Returns true if it reached the server now.
    @discardableResult
    func logDose(_ d: DoseEvent) async -> Bool {
        guard let patientId else { return false }
        if onDeviceDemo {
            guard let scope = readingScope else { return false }
            var history = timeline ?? Timeline(patientId: patientId)
            history.doses.append(d)
            history.doses.sort { $0.takenAt < $1.takenAt }
            saveLocalHistory(history, scope)
            return !watchStorageFailed
        }
        do {
            _ = try await post(.dose(patientId: patientId, d))
            await refreshTimeline()
            return true
        } catch {
            enqueue(.dose(patientId: patientId, d))
            return false
        }
    }

    func refresh() async {
        if onDeviceDemo { await drainWatch(); return }
        await sendPending()
        await refreshTimeline()
    }

    func sendPending() async {
        await drainWatch()
        await drain()
    }

    private func drainWatch() async {
        guard !drainingWatch, let scope = readingScope else { return }
        drainingWatch = true
        defer {
            drainingWatch = false
            watchUploads = readingScope?.pending.count ?? 0
        }
        let client = APIClient(baseURL: scope.server, patientDeviceKey: patientDeviceKey)
        while readingScope == scope {
            let pending = scope.pending
            if pending.isEmpty { return }
            for file in pending {
                guard readingScope == scope else { return }
                do {
                    let window = try JSONDecoder.tremor.decode(MotionWindow.self, from: Data(contentsOf: file))
                    let result: ScoreResult
                    do {
                        if onDeviceDemo {
                            result = try await scoreHere(window)
                        } else {
                            result = try await client.postWindow(window, uploadId: file.deletingPathExtension().lastPathComponent)
                            // The server's model answer for this window, for the Tremor card and the watch.
                            if let d = try? await client.recentModelDecisions(patientId: window.patientId, limit: 3)
                                .first(where: { abs($0.startedAt.timeIntervalSince(window.startedAt)) < 1 }) { noteDecision(d) }
                        }
                        if readingScope == scope { serverReachable = true }
                    } catch {
                        if readingScope == scope { serverReachable = error is APIError }
                        return
                    }
                    let visible = readingScope == scope
                    var history = (visible ? timeline : scope.loadHistory()) ?? Timeline(patientId: scope.patientId)
                    let point = TimelinePoint(at: window.startedAt, result: result)
                    if !history.points.contains(point) {
                        history.points.append(point)
                        history.points.sort { $0.at < $1.at }
                    }
                    try scope.saveHistory(history)
                    try FileManager.default.removeItem(at: file)
                    if visible {
                        timeline = history
                        watchStorageFailed = false
                        show(result, at: window.startedAt, source: .watch)
                        if Date().timeIntervalSince(window.startedAt) < 120, let alert = strap.check(result.reason) {
                            Alerts.shared.post(id: "strap", title: alert.title, body: alert.body)
                        }
                    }
                } catch {
                    if readingScope == scope { watchStorageFailed = true }
                    return
                }
            }
        }
    }

    /// Retries queued readings oldest first.
    func drain() async {
        guard !draining, !outbox.isEmpty, api != nil else { return }
        draining = true
        defer { draining = false }
        var box = outbox
        let sent = await box.drain { [self] item in _ = try await post(item) }
        outbox = box
        if sent > 0 { outbox.save(to: outboxURL) }
    }

    private func refreshTimeline() async {
        guard let scope = readingScope else { return }
        let api = APIClient(baseURL: scope.server, patientDeviceKey: patientDeviceKey)
        do {
            async let b = api.baseline(patientId: scope.patientId)
            async let t = api.timeline(patientId: scope.patientId)
            let (newBaseline, fetchedHistory) = try await (b, t)
            var history = fetchedHistory
            guard readingScope == scope else { return }
            let serverPoints = Set(history.points.map(\.at))
            let cachedPoints = timeline?.points ?? []
            history.points.append(contentsOf: cachedPoints.filter { !serverPoints.contains($0.at) })
            history.points.sort { $0.at < $1.at }
            baseline = newBaseline
            timeline = history
            do { try scope.saveHistory(history) } catch { watchStorageFailed = true }
            serverReachable = true
            pushToWatch()
            if latest == nil, let p = timeline?.points.max(by: { $0.at < $1.at }) {
                latest = p.result; latestAt = p.at; latestSource = nil
                pushToWatch()
            }
        } catch APIError.notFound {
            if readingScope == scope { serverReachable = true }
        } catch {
            if readingScope == scope { serverReachable = false }
        }
    }

    private var readingScope: ReadingScope? {
        guard let patientId else { return nil }
        if onDeviceDemo { return ReadingScope(server: URL(string: "neurosense-local://this-phone")!, patientId: patientId) }
        guard let server else { return nil }
        return ReadingScope(server: server, patientId: patientId)
    }

    private func loadReadingHistory() {
        latest = nil; latestAt = nil; latestSource = nil; baseline = nil
        timeline = readingScope?.loadHistory()
        watchUploads = readingScope?.pending.count ?? 0
        watchStorageFailed = false
        if let point = timeline?.points.last {
            latest = point.result
            latestAt = point.at
        }
    }

    private func post(_ item: Outbox.Item) async throws -> ScoreResult? {
        guard let api else { throw URLError(.badURL) }
        do {
            switch item {
            case let .window(w): let r = try await api.postWindow(w); serverReachable = true; return r
            case let .dose(pid, d): try await api.postDose(patientId: pid, d); serverReachable = true; return nil
            }
        } catch let e as APIError {
            // The server answered. A rejected item would fail forever, so it is not retried.
            serverReachable = true
            if case .http(let status, _) = e, (400..<500).contains(status) { return nil }
            throw e
        } catch {
            serverReachable = false
            throw error
        }
    }

    private func enqueue(_ item: Outbox.Item) {
        outbox.append(item)
        outbox.save(to: outboxURL)
    }

    private func show(_ r: ScoreResult?, at: Date, source: Source) {
        // All-day windows arrive late and out of order; only a newer reading replaces the one shown.
        guard let r, at >= latestAt ?? .distantPast else { return }
        latest = r; latestAt = at; latestSource = source
        pushToWatch()
    }

    private func pushToWatch() {
        let decision = latestDecision.flatMap { d in latestAt.map { abs(d.startedAt.timeIntervalSince($0)) < 1 } == true ? d : nil }
        watch.push(PhoneContext(patientId: isSetUp ? patientId : nil, latest: latest, latestAt: latestAt,
                                usual: baseline?.medianScore, decision: decision))
    }
}

private struct ReadingScope: Equatable {
    let server: URL
    let patientId: String

    private var directory: URL {
        let key = SHA256.hash(data: Data("\(server.absoluteString)\n\(patientId)".utf8))
        return URL.applicationSupportDirectory.appending(path: "readings/\(key.map { String(format: "%02x", $0) }.joined())")
    }

    private var historyURL: URL { directory.appending(path: "history.json") }
    private var pendingURL: URL { directory.appending(path: "pending") }

    var pending: [URL] {
        let files = try? FileManager.default.contentsOfDirectory(at: pendingURL, includingPropertiesForKeys: nil)
        return (files ?? []).filter { $0.pathExtension == "json" }.sorted { $0.lastPathComponent < $1.lastPathComponent }
    }

    func save(_ window: MotionWindow) throws {
        try FileManager.default.createDirectory(at: pendingURL, withIntermediateDirectories: true)
        let file = pendingURL.appending(path: "\(WireDate.format(window.startedAt)).json")
        try JSONEncoder.tremor.encode(window).write(to: file, options: [.atomic, .completeFileProtectionUntilFirstUserAuthentication])
    }

    func loadHistory() -> Timeline? {
        guard let data = try? Data(contentsOf: historyURL) else { return nil }
        return try? JSONDecoder.tremor.decode(Timeline.self, from: data)
    }

    func saveHistory(_ history: Timeline) throws {
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
        try JSONEncoder.tremor.encode(history).write(to: historyURL, options: [.atomic, .completeFileProtectionUntilFirstUserAuthentication])
    }
}

/// The person a guardian looks after. Kept on this iPhone only.
struct GuardianProfile: Codable, Equatable {
    var patientName: String
    var relationship: String = ""
    var patientCode: String?
}

/// Who is using the app and how they signed in. Checked against accounts on this iPhone only, not a server.
struct Account: Codable, Equatable {
    enum Method: String, Codable { case email, phone, apple, google
        var title: String { switch self { case .email: "Email"; case .phone: "Phone"; case .apple: "Apple"; case .google: "Google" } }
    }
    var name: String
    var contact: String
    var method: Method
    var since: Date = .now
    /// The saved account on this iPhone (LocalAccount.id). Nil only for accounts from before local accounts.
    var localId: UUID?

    /// Email in lower case, or phone digits only, so sign-in matches however it was typed.
    var key: String { LocalAccounts.key(contact) }

    var firstName: String { name.split(separator: " ").first.map(String.init) ?? name }

    var initials: String {
        let parts = name.split(separator: " ").prefix(2).compactMap(\.first)
        return parts.isEmpty ? "?" : parts.map { String($0).uppercased() }.joined()
    }

    /// A patient ID from the name, e.g. "Raghu Rao" → "raghu-rao". The user can change it in setup.
    var suggestedPatientId: String {
        let slug = name.lowercased().map { $0.isASCII && ($0.isLetter || $0.isNumber) ? String($0) : "-" }.joined()
        return slug.split(separator: "-").joined(separator: "-").prefix(40).description
    }
}

// Kineon server sign-in, guardian invites (patient Account tab) and tremor alerts (guardian home).
// Twin of android ui/ServerCards.kt and the dashboard's /account and /guardian pages; ServerSession.swift holds the state.
import SwiftUI
import TremorKit

/// Sign in to the Kineon server, or create an account. A patient account uses this iPhone's patient ID.
struct ServerSignInForm: View {
    @Environment(AppModel.self) private var model
    let role: AccountRole
    @State private var register = false
    @State private var email = ""
    @State private var password = ""
    @State private var busy = false

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            Picker("", selection: $register) {
                Text("Sign in").tag(false)
                Text("Create account").tag(true)
            }
            .pickerStyle(.segmented)
            TextField("Email", text: $email)
                .textContentType(.username).keyboardType(.emailAddress)
                .textInputAutocapitalization(.never).autocorrectionDisabled()
            SecureField(register ? "Password (at least 8 characters)" : "Password", text: $password)
                .textContentType(register ? .newPassword : .password)
            if register && role == .patient {
                Text("Patient ID: \(model.patientId ?? "set it in Setup first")").font(.footnote).foregroundStyle(.secondary)
            }
            if let e = model.serverSession.error { Text(e).font(.footnote).foregroundStyle(.red) }
            Button {
                busy = true
                Task {
                    if register {
                        await model.serverSession.register(email: email, password: password, role: role,
                                                           patientId: role == .patient ? model.patientId : nil, api: model.serverAPI)
                    } else {
                        await model.serverSession.signIn(email: email, password: password, api: model.serverAPI)
                    }
                    busy = false
                }
            } label: {
                Text(register ? "Create account" : "Sign in").frame(maxWidth: .infinity)
            }
            .buttonStyle(.borderedProminent)
            .disabled(busy || !email.contains("@") || password.count < (register ? 8 : 1)
                      || (register && role == .patient && model.patientId == nil))
        }
    }
}

/// Patient, in the Account tab: invite a guardian with a one-time code.
struct GuardianInviteSection: View {
    @Environment(AppModel.self) private var model
    @State private var invite: GuardianInvite?

    var body: some View {
        let session = model.serverSession
        Section {
            if let account = session.account, account.role == .patient {
                LabeledContent("Signed in as", value: account.email)
                @Bindable var emergency = model.emergency
                Toggle("Share my location with my guardians in an emergency", isOn: $emergency.shareLocation)
                if model.emergency.locationDenied {
                    Text("Location is off for Kineon. Turn it on in Settings, Kineon, Location.").font(.footnote).foregroundStyle(.red)
                }
                if model.onDeviceDemo && !NeuroSense.isPatientDemoBuild {
                    Text("\"Score on this iPhone\" is on, so your readings stay here and your guardians see nothing. "
                         + "Turn it off in Scoring for guardian emergencies.").font(.footnote).foregroundStyle(.orange)
                }
                if let invite {
                    LabeledContent("Invite code") {
                        Text("\(invite.code.prefix(4))-\(invite.code.dropFirst(4))")
                            .font(.system(.title2, design: .rounded, weight: .semibold)).monospaced().textSelection(.enabled)
                    }
                }
                Button("Create invite code", systemImage: "key.fill") {
                    Task { invite = await session.invite(api: model.serverAPI) }
                }
                Button("Sign out of the server", role: .destructive) {
                    Task { await session.signOut(api: model.serverAPI); invite = nil }
                }
            } else if session.account != nil {
                Text("This server account is a guardian account. Sign out and sign in as the patient.").foregroundStyle(.secondary)
                Button("Sign out", role: .destructive) { Task { await session.signOut(api: model.serverAPI) } }
            } else {
                ServerSignInForm(role: .patient)
            }
        } header: {
            Text("Guardian alerts")
        } footer: {
            Text("After about a minute of tremor your guardians get an emergency on Kineon Guardian, with your location if you share it. "
                 + "You can tell them it's a false alarm. The code works once, for 24 hours.")
        }
        .task(id: session.token) { await session.loadAccount(api: model.serverAPI) }
    }
}

/// Patient, in the Account tab: consent to share with a doctor (a one-time code, for the days chosen), and see or stop
/// each share. Twin of Android DoctorShareCard.
struct DoctorShareSection: View {
    @Environment(AppModel.self) private var model
    @State private var days = 90
    @State private var shareRecord = true
    @State private var agreed = false
    @State private var invite: DoctorInvite?

    private let choices = [(7, "1 week"), (30, "1 month"), (90, "3 months"), (180, "6 months"), (365, "1 year")]

    var body: some View {
        let session = model.serverSession
        if let account = session.account, account.role == .patient {
            Section {
                Picker("Share for", selection: $days) {
                    ForEach(choices, id: \.0) { Text($0.1).tag($0.0) }
                }
                .onChange(of: days) { agreed = false }
                Toggle("Include my medical record", isOn: $shareRecord)
                    .onChange(of: shareRecord) { agreed = false }
                Text("I let the doctor who enters this code see my tremor history, daily summaries, alerts with my guardians' "
                     + "answers, and who my guardians are\(shareRecord ? ", and my medical record" : ""), for \(days) days. "
                     + "Kineon does not diagnose. I can stop sharing at any time here.")
                    .font(.footnote)
                Toggle("I agree", isOn: $agreed)
                if let invite {
                    LabeledContent("Doctor code") {
                        Text("\(invite.code.prefix(4))-\(invite.code.dropFirst(4))")
                            .font(.system(.title2, design: .rounded, weight: .semibold)).monospaced().textSelection(.enabled)
                    }
                }
                Button("Create doctor code", systemImage: "stethoscope") {
                    Task { invite = await session.inviteDoctor(accessDays: days, shareRecord: shareRecord, api: model.serverAPI); agreed = false }
                }
                .disabled(!agreed)
                if let e = session.error { Text(e).font(.footnote).foregroundStyle(.red) }
                ForEach(session.doctors) { d in
                    HStack {
                        VStack(alignment: .leading) {
                            Text(d.displayName ?? d.email)
                            Text("Until \(d.expiresAt.formatted(date: .abbreviated, time: .omitted))"
                                 + (d.shareRecord ? " · with medical record" : ""))
                                .font(.caption).foregroundStyle(.secondary)
                        }
                        Spacer()
                        Button("Stop sharing", role: .destructive) {
                            Task { await session.stopSharing(doctorId: d.doctorId, api: model.serverAPI) }
                        }
                        .buttonStyle(.borderless)
                    }
                }
            } header: {
                Text("Share with a doctor")
            } footer: {
                Text("Your doctor creates a doctor account on the Kineon dashboard. The code works once, for 24 hours.")
            }
            .task(id: session.token) { await session.loadDoctors(api: model.serverAPI) }
        }
    }
}

private let causes: [(String, String)] = [
    ("brushing", "Brushing"), ("electric_toothbrush", "Electric toothbrush"), ("eating_with_hand", "Eating"),
    ("cooking", "Cooking"), ("washing", "Washing"), ("writing", "Writing or typing"), ("walking", "Walking"),
    ("vehicle", "In a vehicle"), ("phone_or_device", "Vibrating device"), ("cold_or_shivering", "Cold or shivering"),
    ("loose_watch", "Loose watch"), ("other", "Something else"),
]

/// Shown wherever a clinical replay's readings appear: they are a real patient's recording, not this watch's.
struct ReplayBanner: View {
    let replay: ClinicalReplay

    private var grade: String? {
        switch replay.currentClinicianGrade {
        case 0: "no tremor"
        case 1: "slight tremor"
        case 2: "mild tremor"
        default: nil
        }
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 3) {
            Label(replay.running ? "Clinical replay playing" : "Clinical replay", systemImage: "play.rectangle.fill")
                .font(.subheadline.weight(.semibold)).foregroundStyle(.indigo)
            Text(replay.label).font(.footnote)
            Text("\(replay.clinicalCase.title): \(replay.clinicalCase.person)").font(.footnote).foregroundStyle(.secondary)
            Text("\(replay.played) of \(replay.total) windows"
                 + (replay.currentExercise.map { " · \($0)" } ?? "")
                 + (grade.map { " · clinician: \($0)" } ?? ""))
                .font(.footnote).foregroundStyle(.secondary)
            Text("Source: \(replay.clinicalCase.source.dataset) (\(replay.clinicalCase.source.licence))")
                .font(.caption2).foregroundStyle(.secondary)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(10)
        .background(Color.indigo.opacity(0.12), in: .rect(cornerRadius: 10, style: .continuous))
    }
}

/// Guardian home: link a patient, see their tremor alerts, and answer each one after calling them.
struct GuardianAlertsCard: View {
    @Environment(AppModel.self) private var model
    @State private var code = ""
    @State private var answering: TremorAlert?

    var body: some View {
        let session = model.serverSession
        Card {
            Label("Tremor alerts", systemImage: "bell.badge.fill")
                .font(.subheadline.weight(.semibold)).foregroundStyle(.red)
            if let r = session.replay { ReplayBanner(replay: r) }
            if let account = session.account, account.role == .guardian {
                if account.patients.isEmpty {
                    Text("Ask your patient for their invite code (Account tab, Guardian alerts) and enter it here.")
                        .foregroundStyle(.secondary)
                    TextField("Invite code", text: $code)
                        .textInputAutocapitalization(.characters).autocorrectionDisabled()
                        .padding(12)
                        .background(Color(.tertiarySystemGroupedBackground), in: .rect(cornerRadius: 12, style: .continuous))
                    if let e = session.error { Text(e).font(.footnote).foregroundStyle(.red) }
                    Button {
                        Task { if await session.link(code: code, api: model.serverAPI) { code = "" } }
                    } label: {
                        Text("Link patient").font(.headline).frame(maxWidth: .infinity).padding(.vertical, 4)
                    }
                    .buttonStyle(.glassProminent)
                    .disabled(code.filter { $0.isLetter || $0.isNumber }.count != 8)
                } else {
                    alertList(session)
                }
            } else if session.account != nil {
                Text("This server account is a patient account. Sign out and sign in as a guardian.").foregroundStyle(.secondary)
                Button("Sign out", role: .destructive) { Task { await session.signOut(api: model.serverAPI) } }
            } else {
                Text("Sign in to the Kineon server to get your patient's tremor alerts.").foregroundStyle(.secondary)
                ServerSignInForm(role: .guardian)
            }
        }
        .task(id: "\(session.token ?? "")|\(session.patientId ?? "")") {
            await session.loadAccount(api: model.serverAPI)
            guard session.signedIn else { return }
            await session.requestNotificationPermission()
            while !Task.isCancelled && session.signedIn {  // refresh while this card is on screen
                await session.refreshAlerts(api: model.serverAPI)
                try? await Task.sleep(for: .seconds(session.replay?.running == true ? 5 : 30))  // quicker during a replay
            }
        }
        .sheet(item: $answering) { a in AnswerSheet(alert: a) }
    }

    @ViewBuilder private func alertList(_ session: ServerSession) -> some View {
        let open = session.alerts.filter { $0.status == .open }
        Text(session.status == nil ? "Checking…"
             : session.status!.sustained ? "Tremor has kept a steady rhythm for several minutes. An alert is open."
             : session.status!.concern ? "Watching: tremor-like movement for about a minute. Not confirmed yet, so no alert."
             : "Nothing sustained right now.")
            .font(.headline)
            .foregroundStyle(session.status?.sustained == true ? .red : session.status?.concern == true ? .orange : .primary)
        Text(session.doctors.isEmpty ? "Your answers are saved for their doctor; the patient has not shared with a doctor yet."
             : "Your answers go to \(session.doctors.map { $0.displayName ?? $0.email }.joined(separator: ", ")) (shared by the patient).")
            .font(.footnote).foregroundStyle(.secondary)
        if open.isEmpty { Text("No alerts waiting for an answer.").foregroundStyle(.secondary) }
        ForEach(open) { a in
            Divider()
            Text("Started \(a.startedAt.formatted(date: .omitted, time: .shortened)) · \(a.tremorWindows) readings at or above \(Int(a.threshold))")
                .font(.subheadline)
            Button {
                answering = a
            } label: {
                Text("I called them. Answer").frame(maxWidth: .infinity)
            }
            .buttonStyle(.borderedProminent)
        }
        let done = Array(session.alerts.filter { $0.status != .open }.prefix(3))
        if !done.isEmpty {
            Divider()
            Text("Recently answered").font(.caption).foregroundStyle(.secondary)
            ForEach(done) { a in
                Text("\(a.startedAt.formatted(date: .omitted, time: .shortened)): \(a.status.rawValue.replacingOccurrences(of: "_", with: " "))\(a.cause.map { " (\($0))" } ?? "")")
                    .font(.footnote).foregroundStyle(.secondary)
            }
        }
        Button("Sign out of the server", role: .destructive) { Task { await session.signOut(api: model.serverAPI) } }
    }
}

private struct AnswerSheet: View {
    @Environment(AppModel.self) private var model
    @Environment(\.dismiss) private var dismiss
    let alert: TremorAlert
    @State private var cause = "brushing"
    @State private var note = ""
    @State private var medication = ""

    var body: some View {
        NavigationStack {
            Form {
                Section("If it was a false positive, what were they doing?") {
                    Picker("Cause", selection: $cause) {
                        ForEach(causes, id: \.0) { Text($0.1).tag($0.0) }
                    }
                }
                Section("Notes") {
                    TextField("Note for the doctor", text: $note, axis: .vertical)
                    TextField("Medication note", text: $medication)
                }
                if let e = model.serverSession.error { Text(e).foregroundStyle(.red) }
                Section {
                    Button("It was tremor") { send(.tremorConfirmed) }
                    Button("False positive") { send(.falsePositive) }
                    Button("Not sure") { send(.unsure) }
                }
            }
            .navigationTitle("What was it?")
            .toolbar { ToolbarItem(placement: .cancellationAction) { Button("Later") { dismiss() } } }
        }
    }

    private func send(_ state: AlertState) {
        let v = AlertVerdict(verdict: state, cause: cause, note: note.isEmpty ? nil : String(note.prefix(500)),
                             medicationNote: medication.isEmpty ? nil : String(medication.prefix(300)))
        Task { if await model.serverSession.answer(alert.id, v, api: model.serverAPI) { dismiss() } }
    }
}

/// Guardian home: the linked patient's latest live phone window, checked every 2 s while on screen and the app is
/// active (15 s when sharing is off for this pairing), then the patient's weekly and monthly trends.
/// Twin of android GuardianLivePhoneReadingCard.
struct GuardianLivePhoneReadingCard: View {
    @Environment(AppModel.self) private var model
    @Environment(\.scenePhase) private var phase
    @State private var now = Date()

    var body: some View {
        let session = model.serverSession
        if let pid = session.patientId, session.account?.role == .guardian {
            Card {
                CardHeader(title: "Live phone readings", symbol: "sensor.tag.radiowaves.forward.fill", tint: .teal)
                if session.liveReadingAccess == false {
                    Text("Live phone sharing is disabled for this pairing.").foregroundStyle(.secondary)
                } else if let r = session.liveReading {
                    ResultSummary(display: ScoreDisplay(r.result, source: .phone)).frame(maxWidth: .infinity)
                    VStack(alignment: .leading, spacing: 3) {
                        if r.result.tremorScore != nil, let hz = r.result.dominantHz {
                            Text("Dominant frequency \(hz.formatted(.number.precision(.fractionLength(1)))) Hz")
                        }
                        Text("Motion sensor · \(r.sampleCount) samples at \(r.sampleRateHz.formatted(.number.precision(.fractionLength(1)))) Hz")
                        Text("Window started \(r.at.formatted(.dateTime.weekday(.abbreviated).hour().minute().second()))")
                        Text(session.liveReadingError ? "Connection interrupted. Showing the last reading."
                             : now.timeIntervalSince(r.at) > 30 ? "Waiting for a new window." : "Recent live reading")
                    }
                    .font(.footnote).foregroundStyle(.secondary)
                } else {
                    Text(session.liveReadingError ? "Cannot reach the server."
                         : session.liveReadingAccess == true ? "Waiting for a live recording on the patient phone."
                         : "Checking for phone readings…")
                        .foregroundStyle(.secondary)
                }
            }
            .task(id: "\(session.token ?? "")|\(pid)|\(phase == .active)") {
                guard phase == .active else { return }
                while !Task.isCancelled {
                    await session.refreshLiveReading(api: model.serverAPI)
                    now = Date()
                    try? await Task.sleep(for: .seconds(session.liveReadingAccess == false ? 15 : 2))
                }
            }
            if let days = session.liveTrends {
                PhoneTrendsCard(days: days) { await session.illustrativeLiveTrends(pid, api: model.serverAPI) }
            }
        }
    }
}

/// Patient Account: the illustrative relay's state, when this phone has a patient relay endpoint (debug builds only).
struct GuardianRelayDemoSection: View {
    @Environment(AppModel.self) private var model

    var body: some View {
        if model.relay.visible(for: "patient") {
            Section {
                LabeledContent("Relay", value: model.relay.status)
            } header: { Text("Illustrative live relay") } footer: {
                Text("Each live recording window sends a fixed demo sample. No reading data is sent.")
            }
        }
    }
}

/// Guardian home: the illustrative relay's state and the last demo sample received.
struct GuardianRelayDemoCard: View {
    @Environment(AppModel.self) private var model

    var body: some View {
        if model.relay.visible(for: "guardian") {
            Card {
                CardHeader(title: "Illustrative live relay", symbol: "dot.radiowaves.left.and.right", tint: .indigo)
                Text(model.relay.status)
                if let at = model.relay.receivedAt {
                    Text("Demo score \(GuardianRelayFixture.sampleScore.formatted())").font(.headline)
                    Text("Received \(at.formatted(.dateTime.hour().minute().second()))").font(.footnote).foregroundStyle(.secondary)
                } else {
                    Text("Waiting for the first demo sample.").foregroundStyle(.secondary)
                }
            }
        }
    }
}

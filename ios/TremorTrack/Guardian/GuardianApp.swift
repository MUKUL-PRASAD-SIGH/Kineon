// The guardian's app: setup (who do you look after?), then home.
// Placeholder: live readings from the patient aren't connected yet, and the screen says so.
import SwiftUI
import TremorKit

struct GuardianApp: View {
    @Environment(AppModel.self) private var model

    var body: some View {
        if model.guardianProfile == nil { GuardianSetup() } else { GuardianHome() }
    }
}

private let relationships = ["Daughter", "Son", "Wife", "Husband", "Partner", "Mother", "Father", "Sister", "Brother", "Friend", "Carer"]

/// Who does the guardian look after? Required before home.
private struct GuardianSetup: View {
    @Environment(AppModel.self) private var model
    @State private var patient = ""
    @State private var relationship = ""
    @State private var confirmLogout = false

    var body: some View {
        NavigationStack {
            Form {
                Section {
                    VStack(alignment: .leading, spacing: 6) {
                        Text("STEP 1 OF 1").font(.caption.weight(.semibold)).foregroundStyle(.secondary)
                        Text("Who do you look after?").font(.largeTitle.weight(.bold))
                        Text("Kineon will show their tremor here once they share it with you. This stays on this iPhone.")
                            .foregroundStyle(.secondary)
                    }
                    .listRowBackground(Color.clear)
                    .listRowInsets(EdgeInsets(top: 8, leading: 4, bottom: 4, trailing: 4))
                }
                Section {
                    TextField("Their name", text: $patient).textContentType(.name)
                    HStack {
                        TextField("Relationship, e.g. Daughter", text: $relationship)
                        Menu {
                            ForEach(relationships, id: \.self) { r in Button(r) { relationship = r } }
                        } label: { Image(systemName: "chevron.up.chevron.down").font(.footnote.weight(.semibold)) }
                        .accessibilityLabel("Choose relationship")
                    }
                }
                Section {
                    Button("Log Out", role: .destructive) { confirmLogout = true }
                }
            }
            .scrollContentBackground(.hidden)
            .headerWash(.indigo)
            .toolbar(.hidden, for: .navigationBar)
            .safeAreaInset(edge: .bottom) {
                Button {
                    model.saveGuardianProfile(GuardianProfile(
                        patientName: patient.trimmingCharacters(in: .whitespaces),
                        relationship: relationship.trimmingCharacters(in: .whitespaces)))
                } label: {
                    Text("Continue").font(.headline).frame(maxWidth: .infinity).padding(.vertical, 6)
                }
                .buttonStyle(.glassProminent)
                .controlSize(.large)
                .disabled(patient.trimmingCharacters(in: .whitespaces).isEmpty)
                .padding(.horizontal, 24).padding(.bottom, 8)
            }
            .appearanceOverlay()
            .logOutDialog($confirmLogout)
        }
    }
}

private struct GuardianHome: View {
    @Environment(AppModel.self) private var model
    @State private var confirmLogout = false
    @State private var code = ""
    @State private var wrong = false

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(spacing: 14) {
                    Card {
                        Label("Looking after", systemImage: "person.fill")
                            .font(.subheadline.weight(.semibold)).foregroundStyle(.indigo)
                        HStack(spacing: 14) {
                            IconTile(symbol: "person.fill", tint: .indigo, size: 44)
                            VStack(alignment: .leading, spacing: 2) {
                                Text(model.linkedPatient?.name ?? model.guardianProfile?.patientName ?? "").font(.title3.weight(.semibold))
                                if let r = model.guardianProfile?.relationship, !r.isEmpty {
                                    Text(r).foregroundStyle(.secondary)
                                }
                            }
                        }
                    }
                    GuardianAlertsCard()
                    GuardianLivePhoneReadingCard()
                    if model.serverSession.liveReadingAccess != true { GuardianRelayDemoCard() }
                    DailySummarySection(role: .guardian)
                    if let linked = model.linkedPatient { readings(linked) } else { addPatient }
                    Card {
                        Label("Account", systemImage: "shield.lefthalf.filled")
                            .font(.subheadline.weight(.semibold)).foregroundStyle(.indigo)
                        Text(model.guardianAccount?.name ?? "").fontWeight(.medium)
                        Text(model.guardianAccount?.contact ?? "").foregroundStyle(.secondary)
                        Button(model.account != nil ? "Switch to Patient" : "Sign in as a Patient", systemImage: "person.fill") {
                            model.switchRole(.patient)
                        }
                    }
                    Button("Log Out", role: .destructive) { confirmLogout = true }
                        .buttonStyle(.glass).controlSize(.large)
                    Disclaimer()
                }
                .padding(.horizontal, 16)
            }
            .navigationTitle(model.guardianAccount.map { "Hello, \($0.firstName)" } ?? "Hello")
            .headerWash(.indigo)
            .toolbar { ToolbarItem(placement: .topBarTrailing) { AppearanceMenu() } }
            .logOutDialog($confirmLogout)
        }
    }

    /// Adds a patient made on this iPhone by their six-digit code, shown in the patient's Account tab.
    private var addPatient: some View {
        Card {
            Label("Tremor readings", systemImage: "waveform.path")
                .font(.subheadline.weight(.semibold)).foregroundStyle(.indigo)
            Text("Not connected yet").font(.headline)
            Text("Enter your patient's code to add them. They find it in their Account tab, under Guardian access.")
                .foregroundStyle(.secondary)
            TextField("Patient code", text: $code)
                .keyboardType(.numberPad)
                .padding(12)
                .background(Color(.tertiarySystemGroupedBackground), in: .rect(cornerRadius: 12, style: .continuous))
                .onChange(of: code) { code = String(code.filter(\.isNumber).prefix(6)); wrong = false }
            if wrong {
                Text("No patient on this iPhone has that code. Check it with them.").font(.footnote).foregroundStyle(.red)
            }
            Button {
                if !model.linkPatient(code: code) { wrong = true }
            } label: {
                Text("Add patient").font(.headline).frame(maxWidth: .infinity).padding(.vertical, 4)
            }
            .buttonStyle(.glassProminent)
            .disabled(code.count != 6)
        }
    }

    /// The added patient's latest reading from this iPhone. Shows "No readings" rather than a guess.
    private func readings(_ linked: AppModel.PatientRef) -> some View {
        // Readings are held on the phone for the patient who is signed in here.
        let sameSession = model.account != nil && model.patientId == linked.patientId
        let display = sameSession ? model.latest.map { ScoreDisplay($0, source: model.latestSource ?? .phone) } : nil
        return Card {
            CardHeader(title: "Tremor readings", symbol: "waveform.path", tint: .indigo,
                       detail: sameSession ? model.latestAt?.shortAgo : nil)
            if let display {
                ResultSummary(display: display).frame(maxWidth: .infinity)
            } else {
                Text("No readings yet").font(.headline)
                Text(sameSession ? "\(linked.name) hasn't recorded a reading yet."
                                 : "Readings appear here while \(linked.name) is signed in on this iPhone.")
                    .foregroundStyle(.secondary)
            }
            Button("Remove patient", role: .destructive) { model.unlinkPatient() }
        }
    }
}

private extension View {
    func logOutDialog(_ isPresented: Binding<Bool>) -> some View { modifier(LogOutDialog(isPresented: isPresented)) }
}

private struct LogOutDialog: ViewModifier {
    @Environment(AppModel.self) private var model
    @Binding var isPresented: Bool
    func body(content: Content) -> some View {
        content.confirmationDialog("Log out of Kineon?", isPresented: $isPresented, titleVisibility: .visible) {
            Button("Log Out", role: .destructive) { model.signOutGuardian() }
        } message: {
            Text("The details you entered as a guardian on this iPhone are deleted.")
        }
    }
}

// Connect, in three steps on one screen: 1 the Kineon server, 2 the guardian's account, 3 the patient's invite code
// (the patient makes it in Kineon, Account, Guardian alerts).
import SwiftUI
import TremorKit

struct ConnectView: View {
    @Environment(GuardianStore.self) private var store
    @State private var email = ""
    @State private var password = ""
    @State private var create = false
    @State private var code = ""
    @State private var busy = false

    var body: some View {
        @Bindable var store = store
        NavigationStack {
            Form {
                Section {
                    VStack(alignment: .leading, spacing: 6) {
                        Text("Look after someone with tremor").font(.title2.weight(.bold))
                        Text("See their watch readings live, and get an emergency with their location if tremor goes on for "
                             + "about a minute. Kineon tracks tremor; it never diagnoses.")
                            .foregroundStyle(.secondary)
                    }
                    .listRowBackground(Color.clear)
                }

                Section {
                    TextField("http://192.168.1.10:8000", text: $store.serverText)
                        .keyboardType(.URL).textInputAutocapitalization(.never).autocorrectionDisabled()
                    Button(busy && store.step == .server ? "Checking…" : "Test connection") { run { await store.checkServer() } }
                        .disabled(busy)
                    if store.serverOK == true { Label("Connected", systemImage: "checkmark.circle.fill").foregroundStyle(.green) }
                } header: {
                    step(1, "Kineon server", done: store.serverOK == true)
                } footer: {
                    Text("The address of the Kineon server your patient's phone sends readings to.")
                }

                if store.serverOK == true {
                    Section {
                        if let a = store.account {
                            LabeledContent("Signed in as", value: a.email)
                        } else {
                            Picker("", selection: $create) {
                                Text("Sign in").tag(false)
                                Text("Create account").tag(true)
                            }
                            .pickerStyle(.segmented)
                            TextField("Email", text: $email)
                                .textContentType(.username).keyboardType(.emailAddress)
                                .textInputAutocapitalization(.never).autocorrectionDisabled()
                            SecureField(create ? "Password (at least 8 characters)" : "Password", text: $password)
                                .textContentType(create ? .newPassword : .password)
                            Button(create ? "Create guardian account" : "Sign in") {
                                run { await store.signIn(email: email, password: password, create: create) }
                            }
                            .disabled(busy || !email.contains("@") || password.count < (create ? 8 : 1))
                        }
                    } header: {
                        step(2, "Your guardian account", done: store.token != nil)
                    }
                }

                if store.token != nil {
                    Section {
                        TextField("Their name, e.g. Aniket", text: $store.patientName).textContentType(.name)
                        TextField("Their phone number (for the Call button)", text: $store.patientPhone)
                            .keyboardType(.phonePad).textContentType(.telephoneNumber)
                        TextField("Invite code, e.g. ABCD-1234", text: $code)
                            .textInputAutocapitalization(.characters).autocorrectionDisabled()
                        Button("Link patient") { run { await store.link(code: code) } }
                            .disabled(busy || code.filter { $0.isLetter || $0.isNumber }.count != 8)
                        Button("Sign out", role: .destructive) { run { await store.signOut() } }
                    } header: {
                        step(3, "Your patient", done: false)
                    } footer: {
                        Text("Ask them for an invite code: Kineon, Account, Guardian alerts, Create invite code. It works once, for 24 hours.")
                    }
                }

                if let e = store.error {
                    Section { Text(e).foregroundStyle(.red) }
                }
            }
            .navigationTitle("Kineon Guardian")
        }
    }

    private func step(_ n: Int, _ title: String, done: Bool) -> some View {
        Label("\(n). \(title)", systemImage: done ? "checkmark.circle.fill" : "\(n).circle")
            .foregroundStyle(done ? .green : .primary)
    }

    private func run(_ work: @escaping @MainActor () async -> Void) {
        busy = true
        Task { await work(); busy = false }
    }
}

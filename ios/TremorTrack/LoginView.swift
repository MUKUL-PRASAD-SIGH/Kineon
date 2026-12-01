// Sign-in screen. Create an account once (name, email or phone, password), then sign in with email or phone and
// password; the account's setup, patient ID and medical details come back with it.
// shortcut: accounts are kept on this iPhone only (LocalAccounts). Apple and Google stay demo placeholders until the
// backend has accounts, the paid Apple Developer Program is set up and there is a Google OAuth client ID.
import SwiftUI

/// What differs between the patient's and the guardian's sign-in.
struct LoginStyle {
    let symbol: String
    let tint: Color
    let title: String
    let blurb: String
}

struct LoginView: View {
    let role: AppModel.Role
    let style: LoginStyle
    /// Sign up (create an account) or log in. The parent owns it so the landing page and this screen agree.
    let signUp: Bool
    let back: () -> Void
    let switchMode: () -> Void

    @Environment(AppModel.self) private var model
    @State private var by: By = .email
    @State private var name = ""
    @State private var email = ""
    @State private var phone = ""
    @State private var password = ""
    @State private var confirm = ""
    @State private var error: String?
    @State private var working = false
    @State private var provider: Account.Method?
    @FocusState private var focus: Field?

    enum By: String, CaseIterable, Identifiable { case email = "Email", phone = "Phone"; var id: Self { self } }
    enum Field { case name, contact, password, confirm }

    var body: some View {
        ScrollView {
            VStack(spacing: 28) {
                header
                form
                if signUp {
                    divider
                    providers
                }
                Text("Accounts are saved on this iPhone only. Apple and Google sign-in are demos for now.")
                    .font(.footnote).foregroundStyle(.secondary).multilineTextAlignment(.center)
                    .padding(.horizontal, 8)
            }
            .padding(.horizontal, 24)
            .padding(.top, 56)
            .padding(.bottom, 24)
        }
        .scrollDismissesKeyboard(.interactively)
        .headerWash(style.tint)
        .overlay(alignment: .topLeading) {
            Button("Back", systemImage: "chevron.left", action: back)
                .labelStyle(.iconOnly).padding(.leading, 20).padding(.top, 8)
        }
        .appearanceOverlay()
        .sheet(item: $provider) { p in ProviderSheet(method: p) { model.signInWithProvider(role: role, $0) } }
        .onChange(of: signUp) { error = nil; password = ""; confirm = "" }
        .onChange(of: by) { error = nil; focus = nil }
    }

    private var header: some View {
        VStack(spacing: 14) {
            IconTile(symbol: style.symbol, tint: style.tint, size: 84)
                .shadow(color: style.tint.opacity(0.35), radius: 16, y: 8)
            Text(signUp ? "Sign up as \(style.title)" : "Log in as \(style.title)")
                .font(.largeTitle.weight(.bold)).multilineTextAlignment(.center)
            Text(signUp ? style.blurb : "Welcome back. Enter the email or phone number and password you signed up with.")
                .font(.body).foregroundStyle(.secondary).multilineTextAlignment(.center)
        }
    }

    private var form: some View {
        VStack(spacing: 14) {
            Picker("Use", selection: $by) {
                ForEach(By.allCases) { Text($0.rawValue).tag($0) }
            }
            .pickerStyle(.segmented)

            VStack(spacing: 0) {
                if signUp {
                    field("person", "Full name", text: $name)
                        .textContentType(.name).textInputAutocapitalization(.words)
                        .focused($focus, equals: .name).submitLabel(.next)
                        .onSubmit { focus = .contact }
                    Divider().padding(.leading, 48)
                }
                Group {
                    if by == .email {
                        field("envelope", "Email address", text: $email)
                            .textContentType(.username).keyboardType(.emailAddress)
                            .textInputAutocapitalization(.never).autocorrectionDisabled()
                    } else {
                        field("phone", "Phone number", text: $phone)
                            .textContentType(.username).keyboardType(.phonePad)
                    }
                }
                .focused($focus, equals: .contact).submitLabel(.next)
                .onSubmit { focus = .password }
                Divider().padding(.leading, 48)
                secure("lock", signUp ? "Password (8 or more characters)" : "Password", text: $password)
                    .textContentType(signUp ? .newPassword : .password)
                    .focused($focus, equals: .password)
                    .submitLabel(signUp ? .next : .go)
                    .onSubmit { if signUp { focus = .confirm } else { submit() } }
                if signUp {
                    Divider().padding(.leading, 48)
                    secure("lock.rotation", "Confirm password", text: $confirm)
                        .textContentType(.newPassword)
                        .focused($focus, equals: .confirm).submitLabel(.go)
                        .onSubmit(submit)
                }
            }
            .background(Color(.secondarySystemGroupedBackground), in: .rect(cornerRadius: 18, style: .continuous))

            if let message = error ?? (showProblem ? problem : nil) {
                Text(message).font(.footnote).foregroundStyle(.red).frame(maxWidth: .infinity, alignment: .leading)
            }

            Button(action: submit) {
                Group {
                    if working { ProgressView() } else { Text(signUp ? "Sign Up" : "Log In").font(.headline) }
                }
                .frame(maxWidth: .infinity).padding(.vertical, 6)
            }
            .buttonStyle(.glassProminent)
            .controlSize(.large)
            .disabled(problem != nil || working)

            Button(signUp ? "Already have an account? Log in" : "No account? Sign up", action: switchMode)
                .font(.subheadline.weight(.semibold))

            if !signUp {
                Text("Forgot your password? It can't be reset yet, because accounts are only on this iPhone.")
                    .font(.caption).foregroundStyle(.secondary).multilineTextAlignment(.center)
            }
        }
    }

    private func field(_ symbol: String, _ prompt: String, text: Binding<String>) -> some View {
        HStack(spacing: 14) {
            Image(systemName: symbol).foregroundStyle(.secondary).frame(width: 20)
            TextField(prompt, text: text)
        }
        .padding(.horizontal, 14)
        .frame(height: 52)
    }

    private func secure(_ symbol: String, _ prompt: String, text: Binding<String>) -> some View {
        HStack(spacing: 14) {
            Image(systemName: symbol).foregroundStyle(.secondary).frame(width: 20)
            SecureField(prompt, text: text)
        }
        .padding(.horizontal, 14)
        .frame(height: 52)
    }

    private var divider: some View {
        HStack(spacing: 12) {
            Rectangle().fill(Color(.separator)).frame(height: 0.5)
            Text("or").font(.footnote).foregroundStyle(.secondary)
            Rectangle().fill(Color(.separator)).frame(height: 0.5)
        }
    }

    private var providers: some View {
        VStack(spacing: 12) {
            ProviderButton(method: .apple) { provider = .apple }
            ProviderButton(method: .google) { provider = .google }
        }
    }

    private var contact: String { (by == .email ? email : phone).trimmingCharacters(in: .whitespaces) }

    /// Show the first problem only once the person has typed into the contact field.
    private var showProblem: Bool { !contact.isEmpty }

    private var problem: String? {
        if signUp, name.trimmingCharacters(in: .whitespaces).isEmpty { return "Enter your name." }
        if let p = by == .email ? Validate.email(contact) : Validate.phone(contact) { return p }
        if password.isEmpty { return "Enter your password." }
        if signUp {
            if password.count < LocalAccounts.minPassword { return "Use at least 8 characters for the password." }
            if confirm != password { return "The passwords don't match." }
        }
        return nil
    }

    private func submit() {
        guard problem == nil, !working else { return }
        working = true
        defer { working = false }
        do {
            if signUp {
                try model.createAccount(role: role, name: name.trimmingCharacters(in: .whitespaces), contact: contact,
                                        method: by == .email ? .email : .phone, password: password)
            } else {
                try model.signIn(role: role, contact: contact, password: password)
            }
            password = ""; confirm = ""
        } catch {
            self.error = error.localizedDescription
            if (error as? AccountError) == .exists || (error as? AccountError) == .notFound { switchMode() }
        }
    }
}

extension Account.Method: Identifiable { var id: Self { self } }

enum Validate {
    static func email(_ s: String) -> String? {
        let t = s.trimmingCharacters(in: .whitespaces)
        let parts = t.split(separator: "@")
        guard parts.count == 2, !parts[0].isEmpty, parts[1].contains("."), !parts[1].hasSuffix("."), !t.contains(" ") else {
            return "Enter a valid email address."
        }
        return nil
    }

    static func phone(_ s: String) -> String? {
        let digits = s.filter(\.isNumber)
        return (10...15).contains(digits.count) ? nil : "Enter a phone number with 10 to 15 digits."
    }
}

/// "Continue with Apple" (black, or white in dark mode) and "Continue with Google" (outlined), as in their guidelines.
private struct ProviderButton: View {
    let method: Account.Method
    let action: () -> Void
    @Environment(\.colorScheme) private var scheme

    var body: some View {
        Button(action: action) {
            HStack(spacing: 8) {
                if method == .apple {
                    Image(systemName: "apple.logo").font(.title3)
                } else {
                    Text("G").font(.title3.weight(.bold))
                        .foregroundStyle(LinearGradient(colors: [.blue, .red, .yellow, .green],
                                                        startPoint: .topLeading, endPoint: .bottomTrailing))
                }
                Text("Continue with \(method.title)").font(.headline)
            }
            .frame(maxWidth: .infinity)
            .frame(height: 52)
            .foregroundStyle(fg)
            .background(bg, in: .capsule)
            .overlay { if method == .google { Capsule().stroke(Color(.separator), lineWidth: 1) } }
        }
        .buttonStyle(.plain)
    }

    private var fg: Color { method == .apple ? (scheme == .dark ? .black : .white) : .primary }
    private var bg: Color { method == .apple ? (scheme == .dark ? .white : .black) : Color(.secondarySystemGroupedBackground) }
}

/// Stands in for the Apple or Google sign-in sheet until real sign-in is set up.
private struct ProviderSheet: View {
    let method: Account.Method
    let done: (Account) -> Void
    @Environment(\.dismiss) private var dismiss
    @State private var name = ""
    @State private var email = ""

    var body: some View {
        NavigationStack {
            Form {
                Section {
                    TextField("Full name", text: $name).textContentType(.name)
                    TextField("Email address", text: $email)
                        .textContentType(.emailAddress).keyboardType(.emailAddress)
                        .textInputAutocapitalization(.never).autocorrectionDisabled()
                } footer: {
                    Text("Demo: \(method.title) sign-in isn't connected yet, so enter the name and email it would share.")
                }
            }
            .navigationTitle("\(method.title) (Demo)")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button("Cancel", systemImage: "xmark") { dismiss() } }
                ToolbarItem(placement: .confirmationAction) {
                    Button("Continue", systemImage: "checkmark") {
                        done(Account(name: name.trimmingCharacters(in: .whitespaces),
                                     contact: email.trimmingCharacters(in: .whitespaces), method: method))
                        dismiss()
                    }
                    .disabled(name.trimmingCharacters(in: .whitespaces).isEmpty || Validate.email(email) != nil)
                }
            }
        }
        .presentationDetents([.medium])
    }
}

import SwiftUI

@main
struct TremorTrackApp: App {
    @State private var model = AppModel()

    init() { Alerts.shared.install() }

    var body: some Scene {
        WindowGroup {
            RootView()
                .environment(model)
                .tint(.teal)
                .preferredColorScheme(model.colorScheme)
        }
    }
}

/// The shell: pick Patient or Guardian, then that role's own sign-in, setup and screens.
/// Whoever is already signed in on this iPhone goes straight to their app.
struct RootView: View {
    @Environment(AppModel.self) private var model
    @Environment(\.scenePhase) private var phase
    /// The landing page starts on "Log in"; "No account? Sign up" switches it.
    @State private var signUp = false

    var body: some View {
        Group {
            if let role = model.pickedRole {
                // The sign-in screen for a role: from the landing page, or "Switch to ...".
                switch role {
                case .patient:
                    LoginView(style: LoginStyle(symbol: "person.fill", tint: .teal, title: "Patient",
                                                blurb: "Sign in to track your tremor and share it with your neurologist and Guardian."),
                              signUp: signUp, back: { model.pickedRole = nil }, switchMode: { signUp.toggle() },
                              find: { model.findAccount(.patient, contact: $0) }) { model.pickedRole = nil; model.signIn($0) }
                case .guardian:
                    LoginView(style: LoginStyle(symbol: "shield.lefthalf.filled", tint: .indigo, title: "Guardian",
                                                blurb: "Sign in to look after a loved one."),
                              signUp: signUp, back: { model.pickedRole = nil }, switchMode: { signUp.toggle() },
                              find: { model.findAccount(.guardian, contact: $0) }) { model.pickedRole = nil; model.signInGuardian($0) }
                }
            } else if model.activeRole == .guardian, model.guardianAccount != nil {
                GuardianApp()
            } else if model.account != nil {
                PatientApp()
            } else if model.guardianAccount != nil {
                GuardianApp()
            } else {
                RoleChooserView(signUp: signUp, switchMode: { signUp.toggle() }) { model.pickedRole = $0 }
            }
        }
        .animation(.default, value: model.account == nil)
        .animation(.default, value: model.guardianAccount == nil)
        .animation(.default, value: picked)
        // Retry queued readings while the app is open.
        .task(id: phase) {
            guard phase == .active, model.isSetUp, model.account != nil else { return }
            await model.refresh()
            while !Task.isCancelled && model.isSetUp && model.account != nil {
                do { try await Task.sleep(for: .seconds(30)) } catch { return }
                guard model.isSetUp, model.account != nil else { return }
                await model.sendPending()
            }
        }
    }
}

extension RootView {
    static func launchFlag(_ key: String) -> Bool {
        #if DEBUG
        UserDefaults.standard.bool(forKey: key)
        #else
        false
        #endif
    }

    static var launchTab: Int {
        #if DEBUG
        UserDefaults.standard.integer(forKey: "uiTab")
        #else
        0
        #endif
    }
}

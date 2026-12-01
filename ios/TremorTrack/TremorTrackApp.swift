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

    /// The role whose screens are showing (nil on the landing and sign-in pages), as the branches below decide.
    private var shownRole: String? {
        if model.pickedRole != nil { return nil }
        if model.activeRole == .guardian, model.guardianAccount != nil { return "guardian" }
        if model.account != nil { return "patient" }
        if model.guardianAccount != nil { return "guardian" }
        return nil
    }

    var body: some View {
        Group {
            if let role = model.pickedRole {
                // The sign-in screen for a role: from the landing page, or "Switch to ...".
                switch role {
                case .patient:
                    LoginView(role: .patient,
                              style: LoginStyle(symbol: "person.fill", tint: .teal, title: "Patient",
                                                blurb: "Sign up to track your tremor and share it with your neurologist and Guardian."),
                              signUp: signUp, back: { model.pickedRole = nil }, switchMode: { signUp.toggle() })
                case .guardian:
                    LoginView(role: .guardian,
                              style: LoginStyle(symbol: "shield.lefthalf.filled", tint: .indigo, title: "Guardian",
                                                blurb: "Sign up to look after a loved one."),
                              signUp: signUp, back: { model.pickedRole = nil }, switchMode: { signUp.toggle() })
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
        .animation(.default, value: model.pickedRole)
        // The illustrative relay connects only while the app is open, in the role on screen.
        .onChange(of: "\(phase == .active)|\(shownRole ?? "")", initial: true) {
            model.relay.setActive(foreground: phase == .active, role: shownRole)
        }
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

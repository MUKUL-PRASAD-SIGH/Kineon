// Kineon Guardian: the app for the person who looks after a patient. Three screens (docs/guardian-app.md):
// Connect (server, account, the patient's invite code), Home (live readings, quiet / watching / emergency), and
// Emergency (full screen: details, map, call, answer). It never diagnoses; SIMULATED is always said.
import SwiftUI
import TremorKit
import UserNotifications

@main
struct KineonGuardianApp: App {
    @State private var store = GuardianStore()
    @Environment(\.scenePhase) private var phase

    init() {
        UNUserNotificationCenter.current().delegate = NotificationPresenter.shared
    }

    var body: some Scene {
        WindowGroup {
            RootView().environment(store)
        }
        .onChange(of: phase) { _, now in if now == .background { GuardianStore.scheduleRefresh() } }
        .backgroundTask(.appRefresh(GuardianStore.refreshTask)) {
            await store.poll()
            GuardianStore.scheduleRefresh()
        }
    }
}

struct RootView: View {
    @Environment(GuardianStore.self) private var store
    /// The emergency the guardian closed the full-screen view for; it reopens for a new one.
    @State private var dismissed: String?

    var body: some View {
        Group {
            if store.step == .ready { HomeView() } else { ConnectView() }
        }
        .task(id: store.step == .ready) {
            guard store.step == .ready else { return }
            await store.refreshAccount()
            await store.requestNotifications()
            while !Task.isCancelled && store.step == .ready {
                await store.poll()
                try? await Task.sleep(for: .seconds(GuardianStore.pollSeconds))
            }
        }
        .fullScreenCover(isPresented: Binding(
            get: { store.live?.emergency.map { $0.state == .open && $0.id != dismissed } ?? false },
            set: { if !$0 { dismissed = store.live?.emergency?.id } })) {
            EmergencyView { dismissed = store.live?.emergency?.id }.environment(store)
        }
    }
}

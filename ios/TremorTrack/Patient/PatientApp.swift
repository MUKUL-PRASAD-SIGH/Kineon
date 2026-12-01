// The patient's app: setup if it isn't done yet, otherwise three tabs: Summary, Tremor, Account.
import SwiftUI

struct PatientApp: View {
    @Environment(AppModel.self) private var model
    /// Debug builds can open a tab with the launch argument `-uiTab N` (used for screenshots).
    @State private var tab = RootView.launchTab

    var body: some View {
        if model.isSetUp {
            TabView(selection: $tab) {
                Tab("Summary", systemImage: "heart.text.square", value: 0) { TodayView() }
                Tab("Tremor", systemImage: "waveform.path", value: 1) { HistoryView() }
                Tab("Account", systemImage: "person.crop.circle", value: 2) { AccountView() }
            }
            .tabBarMinimizeBehavior(.onScrollDown)
            // Guardian emergencies: checks every 10 s while open; shares location only if the patient turned it on.
            .task { await model.emergency.run(session: model.serverSession) { model.serverAPI } }
        } else {
            OnboardingView()
        }
    }
}

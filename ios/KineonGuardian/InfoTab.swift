// Info: the patient (name, phone, ID), what the colours mean, what to do in an emergency, how notifications and
// location sharing work, and settings (server, sign out).
import SwiftUI
import TremorKit
import UserNotifications

struct InfoTab: View {
    @Environment(GuardianStore.self) private var store
    @Environment(\.openURL) private var openURL
    @State private var notifications: UNAuthorizationStatus?
    @State private var confirmSignOut = false

    var body: some View {
        @Bindable var store = store
        let number = GuardianText.emergencyNumber(region: Locale.current.region?.identifier)
        NavigationStack {
            Form {
                Section {
                    TextField("Their name", text: $store.patientName)
                    TextField("Their phone number", text: $store.patientPhone).keyboardType(.phonePad)
                    LabeledContent("Patient ID", value: store.patientId ?? "–")
                } header: {
                    Text("Your patient")
                } footer: {
                    Text("The name and number stay on this iPhone. The number is for the Call button.")
                }

                Section("What the screen means") {
                    meaning("checkmark.shield.fill", .green, "All quiet", "Nothing sustained. Readings arrive about every 10 s while the watch is worn.")
                    meaning("eye.fill", .orange, "Watching", "Some tremor-like movement just now. Not an emergency: no notification.")
                    meaning("exclamationmark.triangle.fill", .red, "Emergency",
                            "About a minute of tremor-like movement. You get a notification with the details and, if shared, the location.")
                    meaning("checkmark.circle.fill", .green, "All clear",
                            "The emergency is over: \(store.name) said it was a false alarm, someone answered, or it stopped for 10 minutes.")
                    meaning("theatermasks.fill", .orange, "SIMULATED", "Made by the watch's Simulate page for a demo. Not a real reading.")
                }

                Section("If there is an emergency") {
                    step(1, "Call \(store.name). Tremor can be distressing even when it is not dangerous.")
                    step(2, "If they don't answer and you are worried, call \(number) or go to them. The map shows where their phone is.")
                    step(3, "Tap \"I checked on them\" and say what it was. Your answer is saved for their doctor.")
                    step(4, "If \(store.name) taps \"It's a false alarm\" on their phone, your screen turns green.")
                }

                Section {
                    LabeledContent("Notifications", value: notificationText)
                    if notifications == .denied {
                        Button("Turn on in Settings") {
                            if let url = URL(string: UIApplication.openSettingsURLString) { openURL(url) }
                        }
                    }
                } header: {
                    Text("Notifications")
                } footer: {
                    Text("They arrive while Kineon Guardian is open or was used recently, so keep it open while you watch. "
                         + "Kineon checks every 5 seconds while it is open.")
                }

                Section("Privacy") {
                    Text("You see \(store.name)'s watch readings, daily totals and emergencies. Their location is shown only while an "
                         + "emergency is open, and only if they turned on sharing. You don't see their medical record.")
                        .font(.subheadline)
                }

                Section("Kineon server") {
                    LabeledContent("Address", value: store.serverText)
                    LabeledContent("Signed in as", value: store.account?.email ?? "–")
                    Button("Sign out", role: .destructive) { confirmSignOut = true }
                }

                Section { Disclaimer().frame(maxWidth: .infinity) }.listRowBackground(Color.clear)
            }
            .navigationTitle("Info")
            .task { notifications = await UNUserNotificationCenter.current().notificationSettings().authorizationStatus }
            .confirmationDialog("Sign out of Kineon Guardian?", isPresented: $confirmSignOut, titleVisibility: .visible) {
                Button("Sign out", role: .destructive) { Task { await store.signOut() } }
            } message: {
                Text("You stop getting \(store.name)'s emergencies on this iPhone until you sign in again.")
            }
        }
    }

    private var notificationText: String {
        switch notifications {
        case .authorized, .provisional, .ephemeral: "On"
        case .denied: "Off"
        case .notDetermined: "Not asked yet"
        default: "–"
        }
    }

    private func meaning(_ symbol: String, _ tint: Color, _ title: String, _ text: String) -> some View {
        HStack(alignment: .top, spacing: 12) {
            Image(systemName: symbol).foregroundStyle(tint).frame(width: 22)
            VStack(alignment: .leading, spacing: 2) {
                Text(title).font(.subheadline.weight(.semibold))
                Text(text).font(.footnote).foregroundStyle(.secondary)
            }
        }
    }

    private func step(_ n: Int, _ text: String) -> some View {
        HStack(alignment: .top, spacing: 12) {
            Text("\(n)").font(.subheadline.weight(.bold)).foregroundStyle(.white)
                .frame(width: 24, height: 24).background(.red, in: .circle)
            Text(text).font(.subheadline)
        }
    }
}

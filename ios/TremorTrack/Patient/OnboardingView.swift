// First run, in the style of Apple's welcome screens: a short welcome, the required health details
// (HealthBasicsView, step 1 of 2), then a native form to connect to the clinic server (step 2 of 2).
import SwiftUI
import TremorKit

struct OnboardingView: View {
    @State private var path: [Step] = []
    enum Step: Hashable { case health, setup }

    var body: some View {
        NavigationStack(path: $path) {
            Welcome { path.append(.health) }
                .navigationDestination(for: Step.self) { step in
                    switch step {
                    case .health: HealthBasicsView { path.append(.setup) }
                    case .setup: SetupForm()
                    }
                }
        }
    }
}

private struct Welcome: View {
    let next: () -> Void

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 32) {
                VStack(alignment: .leading, spacing: 12) {
                    Image(systemName: "waveform.path")
                        .font(.system(size: 52, weight: .semibold))
                        .foregroundStyle(.teal)
                    Text("Welcome to Kineon").font(.largeTitle.weight(.bold))
                    Text("Measure your tremor through the day, so your neurologist sees more than one short visit.")
                        .font(.title3).foregroundStyle(.secondary)
                }
                VStack(alignment: .leading, spacing: 22) {
                    Feature(symbol: "applewatch", title: "Measured on your wrist",
                            text: "Your Apple Watch reads movement 50 times a second, all day.")
                    Feature(symbol: "hand.raised", title: "Everyday movement isn't counted",
                            text: "Brushing, walking and eating are set aside. Only tremor is scored.")
                    Feature(symbol: "pills", title: "Doses next to readings",
                            text: "Log each dose with one tap and see how your tremor follows it.")
                    Feature(symbol: "lock.shield", title: "You decide who sees it",
                            text: "Share a signed report with your clinic, and stop sharing any time.")
                }
            }
            .padding(.horizontal, 28)
            .padding(.top, 48)
        }
        .safeAreaInset(edge: .bottom) {
            VStack(spacing: 10) {
                Button(action: next) {
                    Text("Continue").font(.headline).frame(maxWidth: .infinity).padding(.vertical, 6)
                }
                .buttonStyle(.glassProminent)
                .controlSize(.large)
                Disclaimer()
            }
            .padding(.horizontal, 24)
            .padding(.bottom, 8)
        }
        .toolbar(.hidden, for: .navigationBar)
        .appearanceOverlay()
    }
}

private struct Feature: View {
    let symbol: String, title: String, text: String
    var body: some View {
        HStack(alignment: .top, spacing: 16) {
            Image(systemName: symbol).font(.title2).foregroundStyle(.teal).frame(width: 36)
            VStack(alignment: .leading, spacing: 2) {
                Text(title).font(.headline)
                Text(text).font(.subheadline).foregroundStyle(.secondary)
            }
        }
    }
}

private struct SetupForm: View {
    @Environment(AppModel.self) private var model
    @State private var check: AppModel.ConnectionCheck?
    @State private var checking = false
    @State private var finishing = false

    var body: some View {
        @Bindable var model = model
        Form {
            Section {
                Text("STEP 2 OF 2").font(.caption.weight(.semibold)).foregroundStyle(.secondary)
                    .listRowBackground(Color.clear)
                    .listRowInsets(EdgeInsets(top: 0, leading: 4, bottom: 0, trailing: 4))
            }
            if model.onDeviceDemo {
                Section {
                    Label("Kineon Patient Demo scores recordings on this phone and saves the results here. Nothing is uploaded.",
                          systemImage: "iphone.gen3")
                } header: { Text("On this phone") }
            } else {
            Section {
                TextField("http://192.168.1.10:8000", text: $model.serverText)
                    .keyboardType(.URL).textInputAutocapitalization(.never).autocorrectionDisabled()
                    .onChange(of: model.serverText) { check = nil }
                Button {
                    Task { checking = true; check = await model.testConnection(); checking = false }
                } label: {
                    HStack {
                        Text("Test Connection")
                        Spacer()
                        if checking { ProgressView() }
                        else if let check {
                            Image(systemName: check.ok ? "checkmark.circle.fill" : "xmark.circle.fill")
                                .foregroundStyle(check.ok ? .green : .red)
                        }
                    }
                }
                .disabled(checking || model.server == nil)
            } header: {
                Text("Clinic server")
            } footer: {
                if let check, !check.ok { Text(check.message) }
                else if model.server == nil, !model.serverText.isEmpty { Text("Enter the full address, starting with http://") }
                else { Text("The address your clinic gave you.") }
            }
            }

            Section {
                TextField("Patient ID", text: $model.patientIdText)
                    .textInputAutocapitalization(.never).autocorrectionDisabled()
            } header: {
                Text("Patient ID")
            } footer: {
                Text(model.patientIdText.isEmpty ? "Readings are saved under this ID." : (model.patientProblem ?? "Readings are saved under this ID."))
            }

        }
        .navigationTitle(model.onDeviceDemo ? "Set Up" : "Connect")
        .toolbar { ToolbarItem(placement: .topBarTrailing) { AppearanceMenu() } }
        .navigationBarTitleDisplayMode(.large)
        .safeAreaInset(edge: .bottom) {
            Button {
                Task { finishing = true; await model.finishSetup(); finishing = false }
            } label: {
                Group {
                    if finishing { ProgressView() } else { Text("Done").font(.headline) }
                }
                .frame(maxWidth: .infinity).padding(.vertical, 6)
            }
            .buttonStyle(.glassProminent)
            .controlSize(.large)
            .disabled((!model.onDeviceDemo && model.server == nil) || model.patientId == nil || finishing)
            .padding(.horizontal, 24)
            .padding(.bottom, 8)
        }
    }
}

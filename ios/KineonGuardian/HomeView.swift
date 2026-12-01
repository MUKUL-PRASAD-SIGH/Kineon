// The guardian's three tabs: Now (status, the newest reading, the last hour), History (today, 14 days, past
// emergencies) and Info (the patient, what the screen means, what to do, settings). Polling runs in RootView.
import Charts
import SwiftUI
import TremorKit

struct HomeView: View {
    /// Screenshots can open a tab with the launch argument `-guardianTab N`.
    @State private var tab = UserDefaults.standard.integer(forKey: "guardianTab")

    var body: some View {
        TabView(selection: $tab) {
            Tab("Now", systemImage: "waveform.path.ecg", value: 0) { NowTab() }
            Tab("History", systemImage: "calendar", value: 1) { HistoryTab() }
            Tab("Info", systemImage: "info.circle", value: 2) { InfoTab() }
        }
    }
}

// MARK: - Now

private struct NowTab: View {
    @Environment(GuardianStore.self) private var store

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(spacing: 14) {
                    StatusPanel()
                    ReadingPanel()
                    LastHourPanel()
                    CallButtons()
                    Disclaimer()
                }
                .padding(16)
            }
            .background(Color(.systemGroupedBackground))
            .navigationTitle(store.name)
            .refreshable { await store.poll(); await store.loadHistory(force: true) }
        }
    }
}

/// A rounded card with a small title, used on every tab.
struct Panel<Content: View>: View {
    let title: String
    let symbol: String
    var tint: Color = .indigo
    var trailing: String? = nil
    @ViewBuilder let content: Content

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack {
                Label(title, systemImage: symbol).font(.subheadline.weight(.semibold)).foregroundStyle(tint)
                Spacer()
                if let trailing { Text(trailing).font(.caption).foregroundStyle(.secondary) }
            }
            content
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(16)
        .background(Color(.secondarySystemGroupedBackground), in: .rect(cornerRadius: 20, style: .continuous))
    }
}

struct SimulatedBadge: View {
    var body: some View {
        Text("SIMULATED").font(.caption2.weight(.bold)).padding(.horizontal, 6).padding(.vertical, 2)
            .background(.orange.opacity(0.18), in: .capsule).foregroundStyle(.orange)
    }
}

struct Disclaimer: View {
    var body: some View {
        Text("Kineon tracks tremor and never diagnoses. If you are worried, call them, or call emergency services.")
            .font(.footnote).foregroundStyle(.secondary).multilineTextAlignment(.center).padding(.top, 4)
    }
}

private struct StatusPanel: View {
    @Environment(GuardianStore.self) private var store
    @Environment(\.openURL) private var openURL

    var body: some View {
        let live = store.live
        let (tint, symbol): (Color, String) = switch live?.state {
        case .emergency: (.red, "exclamationmark.triangle.fill")
        case .watching: (.orange, "eye.fill")
        default: (.green, "checkmark.shield.fill")
        }
        VStack(alignment: .leading, spacing: 8) {
            HStack(alignment: .firstTextBaseline) {
                Image(systemName: symbol)
                Text(GuardianText.headline(live, patientName: store.name)).font(.title2.weight(.bold))
            }
            Text(GuardianText.detail(live, patientName: store.name)).font(.subheadline).opacity(0.9)
            Divider().overlay(.white.opacity(0.4))
            HStack {
                Label(GuardianText.watchSeen(live?.watchSeenAt), systemImage: "applewatch").font(.caption)
                Spacer()
                if store.offline {
                    Label("Server unreachable", systemImage: "wifi.slash").font(.caption.weight(.semibold))
                } else if let at = store.updatedAt {
                    Text("Updated \(at.formatted(date: .omitted, time: .standard))").font(.caption)
                }
            }
            .opacity(0.9)
        }
        .foregroundStyle(.white)
        .padding(18)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(tint.gradient, in: .rect(cornerRadius: 22, style: .continuous))
    }
}

private struct ReadingPanel: View {
    @Environment(GuardianStore.self) private var store

    var body: some View {
        Panel(title: "Right now", symbol: "waveform.path",
              trailing: store.live?.reading.map { $0.at.formatted(date: .omitted, time: .standard) }) {
            if let p = store.live?.reading {
                HStack(alignment: .firstTextBaseline) {
                    Text(GuardianText.reading(p)).font(.title3.weight(.semibold))
                    Spacer()
                    if store.live?.readingSimulated == true { SimulatedBadge() }
                }
                if let d = store.live?.decision { Text(GuardianText.model(d)).font(.subheadline).foregroundStyle(.secondary) }
            } else {
                Text("No readings yet").font(.title3.weight(.semibold))
                Text("They arrive about every 10 seconds while \(store.name) wears the watch with Kineon open on their iPhone.")
                    .font(.subheadline).foregroundStyle(.secondary)
            }
        }
    }
}

/// The last hour of scored readings. Refused readings are counted, never drawn as zero.
private struct LastHourPanel: View {
    @Environment(GuardianStore.self) private var store

    var body: some View {
        let start = Date().addingTimeInterval(-3600)
        let hour = store.readings.filter { $0.at >= start }
        let scored = hour.compactMap { p in p.result.tremorScore.map { (at: p.at, score: $0) } }
        let emergencies = store.history.filter { !$0.simulated && $0.lastSeenAt >= start }
        Panel(title: "Last hour", symbol: "chart.xyaxis.line") {
            if hour.isEmpty {
                Text("No watch readings in the last hour.").foregroundStyle(.secondary)
            } else {
                Chart {
                    ForEach(emergencies) { e in
                        RectangleMark(xStart: .value("From", max(e.startedAt, start)), xEnd: .value("To", e.lastSeenAt))
                            .foregroundStyle(.red.opacity(0.15))
                    }
                    ForEach(scored, id: \.at) { p in
                        PointMark(x: .value("Time", p.at), y: .value("Score", p.score))
                            .foregroundStyle(p.score >= 30 ? .red : .indigo).symbolSize(28)
                    }
                }
                .chartXScale(domain: start...Date())
                .chartYScale(domain: 0...100)
                .chartYAxis { AxisMarks(values: [0, 50, 100]) }
                .frame(height: 150)
                Text("\(scored.count) of \(hour.count) readings had a tremor score. The others were not counted "
                     + "(moving, loose watch or not tremor)" + (emergencies.isEmpty ? "." : "; red: an emergency."))
                    .font(.caption).foregroundStyle(.secondary)
            }
        }
    }
}

struct CallButtons: View {
    @Environment(GuardianStore.self) private var store
    @Environment(\.openURL) private var openURL

    var body: some View {
        let number = GuardianText.emergencyNumber(region: Locale.current.region?.identifier)
        HStack(spacing: 10) {
            if let phone = callable(store.patientPhone) {
                Button { openURL(phone) } label: {
                    Label("Call \(store.name)", systemImage: "phone.fill").frame(maxWidth: .infinity).padding(.vertical, 6)
                }
                .buttonStyle(.borderedProminent).tint(.green)
            }
            Button { if let url = URL(string: "tel://\(number)") { openURL(url) } } label: {
                Label("Call \(number)", systemImage: "staroflife.fill").frame(maxWidth: .infinity).padding(.vertical, 6)
            }
            .buttonStyle(.bordered).tint(.red)
        }
    }
}

func callable(_ number: String) -> URL? {
    let digits = number.filter { $0.isNumber || $0 == "+" }
    return digits.count >= 3 ? URL(string: "tel://\(digits)") : nil
}

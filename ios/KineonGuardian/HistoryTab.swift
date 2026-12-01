// History: today's totals and hour-by-hour tremor, the last 14 days, and past emergencies with how each ended.
// Daily totals come from GET /v2/patients/{pid}/daily (local days); "possible tremor" (the model was not sure) is
// always shown apart and never added to tremor.
import Charts
import SwiftUI
import TremorKit

struct HistoryTab: View {
    @Environment(GuardianStore.self) private var store

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(spacing: 14) {
                    TodayPanel()
                    DaysPanel()
                    EmergenciesPanel()
                    if store.daily?.illustrative == true {
                        Label("Illustrative data from an invented demo patient.", systemImage: "info.circle")
                            .font(.footnote).foregroundStyle(.secondary)
                    }
                    Disclaimer()
                }
                .padding(16)
            }
            .background(Color(.systemGroupedBackground))
            .navigationTitle("History")
            .refreshable { await store.loadHistory(force: true) }
            .task { await store.loadHistory(force: true) }
        }
    }
}

private func dayDate(_ s: String) -> Date? {
    let f = DateFormatter()
    f.locale = Locale(identifier: "en_US_POSIX")
    f.dateFormat = "yyyy-MM-dd"
    return f.date(from: s)
}

private struct TodayPanel: View {
    @Environment(GuardianStore.self) private var store

    var body: some View {
        let today = store.daily?.days.first { dayDate($0.date).map(Calendar.current.isDateInToday) ?? false }
        let emergenciesToday = store.history.filter { Calendar.current.isDateInToday($0.startedAt) && !$0.simulated }.count
        Panel(title: "Today", symbol: "sun.max.fill", tint: .orange) {
            if let d = today, d.wornMinutes > 0 {
                Grid(alignment: .leading, horizontalSpacing: 18, verticalSpacing: 12) {
                    GridRow {
                        stat("Tremor", GuardianText.duration(minutes: d.tremorMinutes))
                        stat("Possible tremor", GuardianText.duration(minutes: d.possibleTremorMinutes))
                    }
                    GridRow {
                        stat("Watch worn", GuardianText.duration(minutes: d.wornMinutes))
                        stat("Typical rhythm", d.medianHz.map { String(format: "%.1f Hz", $0) } ?? "–")
                    }
                    GridRow {
                        stat("Worst hour", d.worstHour.map(hourLabel) ?? "–")
                        stat("Emergencies", "\(emergenciesToday)")
                    }
                }
                Chart {
                    ForEach(Array(d.hourlyTremorMinutes.enumerated()), id: \.offset) { h, m in
                        BarMark(x: .value("Hour", h), y: .value("Minutes", m)).foregroundStyle(.orange.gradient)
                    }
                }
                .chartXScale(domain: 0...23)
                .chartXAxis { AxisMarks(values: [0, 6, 12, 18]) { v in AxisValueLabel { Text(hourLabel(v.as(Int.self) ?? 0)) } } }
                .frame(height: 110)
                Text("Minutes of tremor in each hour today.").font(.caption).foregroundStyle(.secondary)
            } else {
                Text("No watch readings today yet.").foregroundStyle(.secondary)
            }
        }
    }

    private func stat(_ title: String, _ value: String) -> some View {
        VStack(alignment: .leading, spacing: 1) {
            Text(title).font(.caption).foregroundStyle(.secondary)
            Text(value).font(.headline.monospacedDigit())
        }
    }
}

private func hourLabel(_ h: Int) -> String {
    switch h {
    case 0: "12 am"
    case 12: "12 pm"
    case 13...: "\(h - 12) pm"
    default: "\(h) am"
    }
}

private struct DaysPanel: View {
    @Environment(GuardianStore.self) private var store

    var body: some View {
        let days = (store.daily?.days ?? []).reversed().compactMap { d in dayDate(d.date).map { (date: $0, day: d) } }
        Panel(title: "Last 14 days", symbol: "calendar") {
            if days.allSatisfy({ $0.day.wornMinutes == 0 }) {
                Text("No watch readings in the last 14 days.").foregroundStyle(.secondary)
            } else {
                Chart {
                    ForEach(days, id: \.date) { d in
                        BarMark(x: .value("Day", d.date, unit: .day), y: .value("Tremor", d.day.tremorMinutes))
                            .foregroundStyle(.indigo.gradient)
                    }
                }
                .frame(height: 130)
                Text("Minutes of tremor per day, from readings that passed the checks. A short bar can mean the watch "
                     + "was worn less that day.")
                    .font(.caption).foregroundStyle(.secondary)
            }
        }
    }
}

private struct EmergenciesPanel: View {
    @Environment(GuardianStore.self) private var store

    var body: some View {
        Panel(title: "Emergencies", symbol: "exclamationmark.triangle", tint: .red,
              trailing: store.history.isEmpty ? nil : "\(store.history.count)") {
            if store.history.isEmpty {
                Text("None so far.").foregroundStyle(.secondary)
            } else {
                ForEach(store.history.prefix(10)) { e in
                    VStack(alignment: .leading, spacing: 3) {
                        HStack {
                            Text(e.startedAt.formatted(.dateTime.day().month(.abbreviated).hour().minute()))
                                .font(.subheadline.weight(.semibold))
                            if e.simulated { SimulatedBadge() }
                            Spacer()
                            Circle().fill(e.state == .open ? .red : e.state == .confirmed ? .orange : .green).frame(width: 8, height: 8)
                        }
                        Text(GuardianText.outcome(e, patientName: store.name)).font(.subheadline)
                        Text(GuardianText.measures(e)).font(.caption).foregroundStyle(.secondary)
                    }
                    if e.id != store.history.prefix(10).last?.id { Divider() }
                }
            }
        }
    }
}

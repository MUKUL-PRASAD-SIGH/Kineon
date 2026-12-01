// Daily tremor summary from the backend (/v2/patients/{pid}/daily, app/sense/daily.py): time worn, minutes of
// tremor, its rhythm, worst hour, bouts and alerts per day. Shown in the patient's Tremor tab and on the guardian
// home. Needs the Kineon server sign-in (ServerSession). Twin of android ui/DailyCards.kt.
import Charts
import SwiftUI
import TremorKit

/// "1 h 12 min", "35 min", "0 min".
func minutesText(_ m: Double) -> String {
    let total = Int(m.rounded())
    if total < 60 { return "\(total) min" }
    return total % 60 == 0 ? "\(total / 60) h" : "\(total / 60) h \(total % 60) min"
}

private func dayDate(_ s: String) -> Date? {
    let f = DateFormatter()
    f.calendar = Calendar(identifier: .gregorian)
    f.locale = Locale(identifier: "en_US_POSIX")
    f.timeZone = .current
    f.dateFormat = "yyyy-MM-dd"
    return f.date(from: s)
}

private func dayLabel(_ s: String) -> String {
    guard let d = dayDate(s) else { return s }
    if Calendar.current.isDateInToday(d) { return "Today" }
    if Calendar.current.isDateInYesterday(d) { return "Yesterday" }
    return d.formatted(.dateTime.weekday(.abbreviated).day().month(.abbreviated))
}

private func hourRange(_ h: Int) -> String {
    let start = Calendar.current.date(bySettingHour: h, minute: 0, second: 0, of: .now) ?? .now
    let end = start.addingTimeInterval(3600)
    return "\(start.formatted(date: .omitted, time: .shortened))–\(end.formatted(date: .omitted, time: .shortened))"
}

/// The whole daily section: today, hour by hour, and the last two weeks.
struct DailySummarySection: View {
    @Environment(AppModel.self) private var model
    var role: AccountRole = .patient

    var body: some View {
        let session = model.serverSession
        VStack(alignment: .leading, spacing: 14) {
            if session.account == nil {
                Card {
                    Label("Daily summary", systemImage: "chart.bar.xaxis").font(.subheadline.weight(.semibold))
                        .foregroundStyle(.teal)
                    Text(role == .patient
                         ? "Sign in to the Kineon server (Account, Guardian alerts) to see your tremor time per day."
                         : "Sign in above to see your patient's tremor time per day.")
                        .foregroundStyle(.secondary)
                }
            } else if let daily = session.daily, let today = daily.days.first {
                if let r = session.replay { ReplayBanner(replay: r) }
                TodayCard(day: today)
                HourlyCard(day: today)
                TwoWeeksCard(days: daily.days)
                if daily.illustrative {
                    Label("Illustrative data from an invented demo patient.", systemImage: "info.circle")
                        .font(.footnote).foregroundStyle(.secondary)
                }
                Text("From watch readings of about 10 seconds each. \"Not sure\" is shown apart and never added to "
                     + "tremor time. A summary for your doctor, not a diagnosis.")
                    .font(.caption).foregroundStyle(.secondary)
            } else {
                Card {
                    Label("Daily summary", systemImage: "chart.bar.xaxis").font(.subheadline.weight(.semibold))
                        .foregroundStyle(.teal)
                    if let e = session.error { Text(e).font(.footnote).foregroundStyle(.red) } else { ProgressView() }
                }
            }
        }
        .task(id: "\(session.token ?? "")|\(session.patientId ?? "")|\(session.account?.id ?? "")") {
            await session.loadAccount(api: model.serverAPI)
            await session.loadDaily(api: model.serverAPI)
        }
    }
}

private struct TodayCard: View {
    let day: DaySummary

    var body: some View {
        Card {
            Label(dayLabel(day.date), systemImage: "calendar").font(.subheadline.weight(.semibold)).foregroundStyle(.teal)
            if day.wornMinutes == 0 {
                Text("No watch readings yet").font(.headline)
                Text("Wear the watch and keep the iPhone nearby; readings appear here as they are scored.")
                    .foregroundStyle(.secondary)
            } else {
                VStack(alignment: .leading, spacing: 2) {
                    Text(minutesText(day.tremorMinutes)).font(.system(.largeTitle, design: .rounded, weight: .semibold))
                    Text("of tremor" + (day.tremorShare.map { ", \(Int(($0 * 100).rounded()))% of the time worn" } ?? ""))
                        .foregroundStyle(.secondary)
                }
                Grid(alignment: .leading, horizontalSpacing: 16, verticalSpacing: 10) {
                    GridRow {
                        Stat(title: "Worn", value: minutesText(day.wornMinutes), symbol: "applewatch")
                        Stat(title: "Typical rhythm", value: day.medianHz.map { String(format: "%.1f Hz", $0) } ?? "–",
                             symbol: "waveform")
                    }
                    GridRow {
                        Stat(title: "Worst hour", value: day.worstHour.map(hourRange) ?? "–", symbol: "clock")
                        Stat(title: "Strength (score)",
                             value: day.medianScore.map { "\(Int($0))" + (day.highScore.map { ", up to \(Int($0))" } ?? "") } ?? "–",
                             symbol: "gauge.with.dots.needle.50percent")
                    }
                    GridRow {
                        Stat(title: "Bouts", value: day.tremorBouts == 0 ? "None"
                             : "\(day.tremorBouts), longest \(minutesText(day.longestBoutMinutes))", symbol: "repeat")
                        Stat(title: "Not sure", value: minutesText(day.possibleTremorMinutes), symbol: "questionmark.circle")
                    }
                    GridRow {
                        Stat(title: "Alerts", value: day.alerts == 0 ? "None" : "\(day.alerts)", symbol: "bell")
                        Stat(title: "Not enough data", value: minutesText(day.wornMinutes - day.judgedMinutes),
                             symbol: "exclamationmark.triangle")
                    }
                }
            }
        }
    }
}

private struct Stat: View {
    let title: String
    let value: String
    let symbol: String

    var body: some View {
        VStack(alignment: .leading, spacing: 2) {
            Label(title, systemImage: symbol).font(.caption).foregroundStyle(.secondary)
            Text(value).font(.subheadline.weight(.semibold))
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }
}

private struct HourlyCard: View {
    let day: DaySummary
    private struct Bar: Identifiable { let hour: Int; let minutes: Double; var id: Int { hour } }

    var body: some View {
        let bars = day.hourlyTremorMinutes.enumerated().map { Bar(hour: $0.offset, minutes: $0.element) }
        Card {
            Label("Hour by hour", systemImage: "chart.bar.fill").font(.subheadline.weight(.semibold)).foregroundStyle(.teal)
            if day.tremorMinutes == 0 {
                Text("No tremor recorded today.").foregroundStyle(.secondary)
            } else {
                Chart(bars) { b in
                    BarMark(x: .value("Hour", b.hour), y: .value("Minutes", b.minutes))
                        .foregroundStyle(b.hour == day.worstHour ? Color.orange : Color.teal)
                }
                .chartXScale(domain: 0...23)
                .chartXAxis { AxisMarks(values: [0, 6, 12, 18, 23]) { v in
                    AxisGridLine()
                    AxisValueLabel { if let h = v.as(Int.self) { Text(h == 23 ? "24" : "\(h)") } }
                } }
                .chartYAxisLabel("min")
                .frame(height: 140)
                .accessibilityLabel("Tremor minutes per hour today")
            }
        }
    }
}

private struct TwoWeeksCard: View {
    let days: [DaySummary]
    private struct Bar: Identifiable { let day: Date; let kind: String; let minutes: Double; var id: String { "\(day)\(kind)" } }

    var body: some View {
        let bars = days.reversed().flatMap { d -> [Bar] in
            guard let at = dayDate(d.date) else { return [] }
            return [Bar(day: at, kind: "Tremor", minutes: d.tremorMinutes),
                    Bar(day: at, kind: "Not sure", minutes: d.possibleTremorMinutes)]
        }
        Card {
            Label("Last \(days.count) days", systemImage: "calendar.badge.clock").font(.subheadline.weight(.semibold))
                .foregroundStyle(.teal)
            Chart(bars) { b in
                BarMark(x: .value("Day", b.day, unit: .day), y: .value("Minutes", b.minutes))
                    .foregroundStyle(by: .value("Kind", b.kind))
            }
            .chartForegroundStyleScale(["Tremor": Color.teal, "Not sure": Color.teal.opacity(0.3)])
            .chartYAxisLabel("min")
            .frame(height: 160)
            ForEach(days.prefix(7)) { d in
                Divider()
                HStack {
                    Text(dayLabel(d.date)).frame(width: 110, alignment: .leading)
                    Text(d.wornMinutes == 0 ? "Not worn" : minutesText(d.tremorMinutes)).fontWeight(.medium)
                    Spacer()
                    if let hz = d.medianHz { Text(String(format: "%.1f Hz", hz)).foregroundStyle(.secondary) }
                    if d.alerts > 0 { Image(systemName: "bell.fill").foregroundStyle(.red).accessibilityLabel("Alert") }
                }
                .font(.subheadline)
            }
        }
    }
}

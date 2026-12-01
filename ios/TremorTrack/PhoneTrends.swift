// Weekly and monthly tremor trends: four colour-coded series (this week and the three before, or this month and the
// three before) of daily average scores, UTC days, weeks starting Monday. Used on the patient's History (their own
// readings) and on the guardian home (the linked patient's live phone readings). Twin of android ui/PhoneTrends.kt.
import Charts
import SwiftUI
import TremorKit

struct PhoneTrendsCard: View {
    /// Daily summaries of real readings.
    let days: [LivePhoneDay]
    /// Loads synthetic preview days for dates with no real readings; an empty list when unavailable.
    var loadIllustrative: (() async -> [LivePhoneDay])? = nil

    @State private var monthly = false
    @State private var illustrative: [LivePhoneDay] = []

    static let colors: [Color] = [Color(red: 0, green: 0.59, blue: 0.53), Color(red: 0.45, green: 0.4, blue: 0.89),
                                  Color(red: 0.82, green: 0.47, blue: 0.13), Color(red: 0.77, green: 0.3, blue: 0.52)]

    private static var utc: Calendar {
        var c = Calendar(identifier: .gregorian)
        c.timeZone = TimeZone(identifier: "UTC")!
        c.firstWeekday = 2  // Monday
        return c
    }

    private static func key(_ d: Date) -> String {
        let c = utc.dateComponents([.year, .month, .day], from: d)
        return String(format: "%04d-%02d-%02d", c.year!, c.month!, c.day!)
    }

    struct Period: Identifiable {
        let index: Int
        let name: String
        let days: [LivePhoneDay?]
        var id: Int { index }
        var hasScores: Bool { days.contains { $0?.averageScore != nil } }
    }

    private var today: Date { Date() }
    private var todayKey: String { Self.key(today) }
    private var recordedKeys: Set<String> { Set(days.map(\.day)) }
    /// Illustrative days only fill past dates that have no real readings.
    private var pastIllustrative: [LivePhoneDay] {
        illustrative.filter { $0.day < todayKey && !recordedKeys.contains($0.day) }
    }

    private var periods: [Period] {
        let cal = Self.utc
        let byDay = Dictionary((pastIllustrative + days).map { ($0.day, $0) }, uniquingKeysWith: { _, real in real })
        var weekFmt = Date.FormatStyle().day().month(.abbreviated)
        weekFmt.timeZone = TimeZone(identifier: "UTC")!
        var monthFmt = Date.FormatStyle().month(.abbreviated).year()
        monthFmt.timeZone = TimeZone(identifier: "UTC")!
        return (0..<4).map { i in
            if monthly {
                let start = cal.date(byAdding: .month, value: -i, to: cal.dateInterval(of: .month, for: today)!.start)!
                let count = cal.range(of: .day, in: .month, for: start)!.count
                let list = (0..<count).map { byDay[Self.key(cal.date(byAdding: .day, value: $0, to: start)!)] }
                return Period(index: i, name: start.formatted(monthFmt), days: list)
            } else {
                let start = cal.date(byAdding: .weekOfYear, value: -i, to: cal.dateInterval(of: .weekOfYear, for: today)!.start)!
                let list = (0..<7).map { byDay[Self.key(cal.date(byAdding: .day, value: $0, to: start)!)] }
                let end = cal.date(byAdding: .day, value: 6, to: start)!
                return Period(index: i, name: i == 0 ? "This week" : "\(start.formatted(weekFmt))–\(end.formatted(weekFmt))", days: list)
            }
        }
    }

    var body: some View {
        let ps = periods
        let current = ps[0].days.compactMap { $0 }.filter { recordedKeys.contains($0.day) }
        let recorded = current.reduce(0) { $0 + $1.windows }
        let scored = current.reduce(0) { $0 + $1.scoredWindows }
        let average = scored > 0 ? current.reduce(0.0) { $0 + ($1.averageScore ?? 0) * Double($1.scoredWindows) } / Double(scored) : nil
        let low = current.compactMap(\.minScore).min()
        let high = current.compactMap(\.maxScore).max()

        Card {
            CardHeader(title: monthly ? "Monthly tremor trends" : "Weekly tremor trends", symbol: "chart.xyaxis.line", tint: .indigo)
            Picker("Period", selection: $monthly) {
                Text("Weekly").tag(false)
                Text("Monthly").tag(true)
            }
            .pickerStyle(.segmented)
            Text(monthly ? "Daily average score out of 100 · calendar months (UTC)"
                 : "Daily average score out of 100 · weeks start Monday (UTC)")
                .font(.footnote).foregroundStyle(.secondary)
            if !pastIllustrative.isEmpty {
                Label("Includes illustrative history", systemImage: "info.circle").font(.caption).foregroundStyle(.secondary)
            }
            if !ps.contains(where: \.hasScores) {
                Text("Waiting for scored windows to plot.").foregroundStyle(.secondary)
            } else {
                chart(ps)
                legend(ps)
            }
            if recorded > 0 {
                Text("\(scored) of \(recorded) sensor windows scored \(monthly ? "this month" : "this week")")
                    .font(.subheadline.weight(.semibold))
                if let average, let low, let high {
                    Text("Average \(Int(average.rounded())) · range \(Int(low.rounded()))–\(Int(high.rounded()))")
                        .font(.footnote).foregroundStyle(.secondary)
                }
            }
        }
        .task(id: todayKey) {
            if let loadIllustrative { illustrative = await loadIllustrative() }
        }
    }

    private func chart(_ ps: [Period]) -> some View {
        Chart {
            ForEach(ps.reversed()) { p in
                ForEach(Array(p.days.enumerated()), id: \.offset) { day, reading in
                    if let v = reading?.averageScore {
                        LineMark(x: .value("Day", day + 1), y: .value("Score", min(max(v, 0), 100)),
                                 series: .value("Period", p.name))
                            .foregroundStyle(Self.colors[p.index])
                            .interpolationMethod(.linear)
                        PointMark(x: .value("Day", day + 1), y: .value("Score", min(max(v, 0), 100)))
                            .foregroundStyle(Self.colors[p.index])
                            .symbolSize(24)
                    }
                }
            }
        }
        .chartYScale(domain: 0...100)
        .chartYAxis { AxisMarks(values: [0, 25, 50, 75, 100]) }
        .chartXScale(domain: 1...(monthly ? 31 : 7))
        .chartXAxis {
            if monthly {
                AxisMarks(values: [1, 5, 10, 15, 20, 25, 31])
            } else {
                AxisMarks(values: Array(1...7)) { v in
                    AxisGridLine()
                    AxisValueLabel { Text(["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"][(v.as(Int.self) ?? 1) - 1]) }
                }
            }
        }
        .frame(height: 180)
        .accessibilityLabel(monthly ? "Daily average tremor scores for four calendar months"
                            : "Daily average tremor scores for four calendar weeks")
    }

    private func legend(_ ps: [Period]) -> some View {
        // Each line is named, not only coloured.
        VStack(alignment: .leading, spacing: 4) {
            ForEach(ps) { p in
                HStack(spacing: 6) {
                    Circle().fill(Self.colors[p.index]).frame(width: 8, height: 8)
                    Text(p.name + (p.hasScores ? "" : " · no scores")).font(.caption).foregroundStyle(.secondary)
                }
            }
        }
    }
}

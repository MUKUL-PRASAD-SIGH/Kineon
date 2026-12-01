// The exportable doctor report, rendered on the phone:
//  - PDF: several pages (summary and timeline; after-dose, day × hour heatmap and daily table; patient and doses;
//    live recording with waveform and spectrum), for printing and the record.
//  - Chart image: page 1 as a PNG.
//  - Interactive report: an HTML file with zoomable charts (HTMLReport).
// None of them is signed: the verified, signed report comes from the clinic dashboard (export with consent).
import Charts
import SwiftUI
import TremorKit
import UIKit

enum ReportText {
    static func scoreText(_ w: LiveTremor.WindowScore) -> String {
        if w.queued { return "Saved on phone, not yet scored" }
        guard let r = w.result else { return "Not scored" }
        switch ScoreDisplay(r, source: .phone) {
        case let .score(v, low, high):
            return "Score \(Int(v.rounded()))" + (low.flatMap { l in high.map { " (likely \(Int(l.rounded()))–\(Int($0.rounded())))" } } ?? "")
        case let .notEnoughData(reason):
            return "Not enough data: \(reason)"
        }
    }

    static func n(_ v: Double?) -> String { v.map { String(Int($0.rounded())) } ?? "–" }
}

// MARK: - Pages

private let pageSize = CGSize(width: 612, height: 792)

private struct Page<Content: View>: View {
    let a: ReportAnalysis
    let number: Int
    let total: Int
    @ViewBuilder var content: Content

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            HStack(alignment: .firstTextBaseline) {
                VStack(alignment: .leading, spacing: 2) {
                    Text("Kineon tremor report").font(.system(size: 18, weight: .bold))
                    Text([a.input.patientName, "Patient ID \(a.input.patientId)", a.input.periodLabel]
                        .compactMap { $0 }.joined(separator: " · "))
                        .font(.system(size: 10)).foregroundStyle(.secondary)
                }
                Spacer()
                Text(a.input.created.formatted(date: .abbreviated, time: .shortened)).font(.system(size: 9)).foregroundStyle(.secondary)
            }
            if number == 1, a.input.illustrative || a.input.simulated {
                VStack(alignment: .leading, spacing: 2) {
                    if a.input.illustrative { flag("History is ILLUSTRATIVE data from an invented demo patient.") }
                    if a.input.simulated { flag("The live recording uses a SIMULATED signal.") }
                }
            }
            content
            Spacer(minLength: 0)
            Divider()
            HStack(alignment: .top) {
                Text("Scores are 0–100 tremor intensity from 10-second wrist windows; refused readings are never counted as zero. Kineon tracks tremor. It doesn't diagnose. Exported from the patient's phone and not signed; for a verified report use the clinic dashboard.")
                    .font(.system(size: 7.5)).foregroundStyle(.secondary)
                Spacer(minLength: 12)
                Text("Page \(number) of \(total)").font(.system(size: 8)).foregroundStyle(.secondary)
            }
        }
        .padding(32)
        .frame(width: pageSize.width, height: pageSize.height, alignment: .topLeading)
        .background(.white)
        .foregroundStyle(.black)
        .environment(\.colorScheme, .light)
    }

    private func flag(_ s: String) -> some View { Text(s).font(.system(size: 9.5, weight: .semibold)).foregroundStyle(.orange) }
}

private func heading(_ title: String, _ detail: String? = nil) -> some View {
    HStack(alignment: .firstTextBaseline, spacing: 6) {
        Text(title).font(.system(size: 13, weight: .semibold))
        if let detail { Text(detail).font(.system(size: 9)).foregroundStyle(.secondary) }
    }
}

private func stat(_ value: String, _ label: String) -> some View {
    VStack(alignment: .leading, spacing: 1) {
        Text(value).font(.system(size: 16, weight: .bold)).monospacedDigit()
        Text(label).font(.system(size: 8)).foregroundStyle(.secondary)
    }
    .frame(maxWidth: .infinity, alignment: .leading)
    .padding(7)
    .overlay(RoundedRectangle(cornerRadius: 6).stroke(Color.gray.opacity(0.3), lineWidth: 0.5))
}

private struct SummaryPage: View {
    let a: ReportAnalysis

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            LazyVGrid(columns: Array(repeating: GridItem(.flexible(), spacing: 6), count: 5), spacing: 6) {
                stat("\(a.readings.count)", "scored readings")
                stat("\(a.refusedCount)", "not enough data")
                stat(ReportText.n(a.mean), "average score")
                stat("\(ReportText.n(a.p10))–\(ReportText.n(a.p90))", "typical range (10–90%)")
                stat(ReportText.n(a.maxScore), "highest")
                stat(ReportText.n(a.input.usual), "usual level")
                stat(a.aboveUsualPct.map { "\(Int($0.rounded()))%" } ?? "–", "readings above usual")
                stat(a.medianHz.map { $0.formatted(.number.precision(.fractionLength(1))) + " Hz" } ?? "–", "typical frequency")
                stat("\(a.days.filter { $0.readings > 0 }.count)", "days with readings")
                stat("\(a.doses.count)", "doses logged")
            }

            heading("Tremor over time", "shaded: likely range · dashed: usual level · purple: doses")
            if a.readings.isEmpty {
                Text("No scored readings in this period.").font(.system(size: 10)).foregroundStyle(.secondary)
            } else {
                Chart {
                    ForEach(Array(zip(a.readings, Gaps.segments(a.readings.map(\.at)))), id: \.0.at) { r, seg in
                        if let lo = r.low, let hi = r.high {
                            AreaMark(x: .value("Time", r.at), yStart: .value("Low", lo), yEnd: .value("High", hi), series: .value("Run", seg))
                                .foregroundStyle(.teal.opacity(0.15))
                        }
                        LineMark(x: .value("Time", r.at), y: .value("Score", r.score), series: .value("Run", seg))
                            .foregroundStyle(.teal).lineStyle(StrokeStyle(lineWidth: 1.2))
                    }
                    if let u = a.input.usual {
                        RuleMark(y: .value("Usual", u)).lineStyle(StrokeStyle(lineWidth: 0.8, dash: [3, 3])).foregroundStyle(.gray)
                    }
                    ForEach(a.doses, id: \.takenAt) { d in
                        RuleMark(x: .value("Dose", d.takenAt)).foregroundStyle(.indigo.opacity(0.35)).lineStyle(StrokeStyle(lineWidth: 0.7))
                    }
                }
                .chartYScale(domain: 0...100)
                .chartXScale(domain: a.input.periodStart...a.input.periodEnd)
                .chartYAxis { AxisMarks(position: .leading, values: [0, 25, 50, 75, 100]) }
                .frame(height: 210)

                heading("Dominant frequency", "Hz, each scored reading")
                Chart(a.readings.filter { $0.hz != nil }, id: \.at) { r in
                    PointMark(x: .value("Time", r.at), y: .value("Hz", r.hz!)).symbolSize(6).foregroundStyle(.orange)
                }
                .chartYScale(domain: 2...13)
                .chartXScale(domain: a.input.periodStart...a.input.periodEnd)
                .chartYAxis { AxisMarks(position: .leading, values: [3, 6, 9, 12]) }
                .frame(height: 95)
            }

            if !a.refusals.isEmpty {
                heading("Why readings were not scored")
                VStack(alignment: .leading, spacing: 2) {
                    ForEach(a.refusals.prefix(6), id: \.reason) { r in
                        HStack { Text(r.reason); Spacer(); Text("\(r.count)").monospacedDigit() }.font(.system(size: 9))
                    }
                }
            }
        }
    }
}

private struct PatternsPage: View {
    let a: ReportAnalysis

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            heading("Tremor after a dose", "average score per 30 minutes after the most recent dose; orange = clearly above usual")
            if a.afterDose.isEmpty {
                Text("Needs logged doses and readings after them.").font(.system(size: 10)).foregroundStyle(.secondary)
            } else {
                Chart(a.afterDose, id: \.startMin) { b in
                    BarMark(x: .value("Minutes", "\(b.startMin)"), y: .value("Score", b.mean), width: .ratio(0.7))
                        .foregroundStyle(UsualComparison(score: b.mean, baseline: a.input.usual) == .higher ? Color.orange : .indigo)
                        .annotation(position: .top) { Text("\(Int(b.mean.rounded()))").font(.system(size: 7)) }
                    if let u = a.input.usual {
                        RuleMark(y: .value("Usual", u)).lineStyle(StrokeStyle(lineWidth: 0.8, dash: [3, 3])).foregroundStyle(.gray)
                    }
                }
                .chartXAxisLabel("minutes after dose", alignment: .center)
                .frame(height: 140)
            }

            heading("When tremor is high: day × hour", "average score per hour, last 14 days")
            Heatmap(a: a).frame(height: 230)

            heading("Day by day")
            DayTable(days: Array(a.days.suffix(18)))
        }
    }
}

private struct Heatmap: View {
    let a: ReportAnalysis

    var body: some View {
        let days = Array(Set(a.heat.map(\.day))).sorted().suffix(14)
        let top = max(50, a.heat.map(\.mean).max() ?? 0)
        let cells = Dictionary(uniqueKeysWithValues: a.heat.map { ("\($0.day.timeIntervalSince1970):\($0.hour)", $0) })
        if days.isEmpty {
            Text("No scored readings in this period.").font(.system(size: 10)).foregroundStyle(.secondary)
        } else {
            VStack(alignment: .leading, spacing: 1) {
                HStack(spacing: 1) {
                    Text("").frame(width: 62)
                    ForEach(0..<24, id: \.self) { h in Text("\(h)").font(.system(size: 6.5)).frame(maxWidth: .infinity) }
                }
                ForEach(days, id: \.self) { d in
                    HStack(spacing: 1) {
                        Text(d.formatted(.dateTime.weekday(.abbreviated).day().month(.abbreviated))).font(.system(size: 7.5)).frame(width: 62, alignment: .leading)
                        ForEach(0..<24, id: \.self) { h in
                            let c = cells["\(d.timeIntervalSince1970):\(h)"]
                            let f = min(1, (c?.mean ?? 0) / top)
                            let high = c.map { UsualComparison(score: $0.mean, baseline: a.input.usual) == .higher } ?? false
                            Rectangle()
                                .fill(c == nil ? Color.gray.opacity(0.08) : (high ? Color.orange : Color.teal).opacity(0.18 + 0.82 * f))
                                .overlay { if let c { Text("\(Int(c.mean.rounded()))").font(.system(size: 6)).foregroundStyle(f > 0.55 ? .white : .black) } }
                                .frame(maxWidth: .infinity)
                        }
                    }
                    .frame(maxHeight: 14)
                }
                Text("Teal: at or below usual · orange: clearly above usual · hours across the top").font(.system(size: 7)).foregroundStyle(.secondary)
            }
        }
    }
}

private struct DayTable: View {
    let days: [ReportAnalysis.Day]

    var body: some View {
        Grid(alignment: .trailing, horizontalSpacing: 10, verticalSpacing: 2) {
            GridRow {
                Text("Day").gridColumnAlignment(.leading)
                Text("Scored"); Text("Not enough data"); Text("Average"); Text("Highest"); Text("% above usual"); Text("Doses")
            }
            .font(.system(size: 8, weight: .semibold)).foregroundStyle(.secondary)
            ForEach(days, id: \.date) { d in
                GridRow {
                    Text(d.date.formatted(.dateTime.weekday(.abbreviated).day().month(.abbreviated)))
                    Text("\(d.readings)"); Text("\(d.refused)"); Text(ReportText.n(d.mean)); Text(ReportText.n(d.max))
                    Text(d.aboveUsualPct.map { "\(Int($0.rounded()))%" } ?? "–"); Text("\(d.doses)")
                }
                .font(.system(size: 8.5).monospacedDigit())
            }
        }
    }
}

private struct PatientPage: View {
    let a: ReportAnalysis

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            heading("Patient")
            if a.medicalLines.isEmpty {
                Text("No medical details entered.").font(.system(size: 10)).foregroundStyle(.secondary)
            } else {
                Grid(alignment: .leading, horizontalSpacing: 14, verticalSpacing: 3) {
                    ForEach(a.medicalLines, id: \.0) { k, v in
                        GridRow { Text(k).foregroundStyle(.secondary); Text(v) }.font(.system(size: 9.5))
                    }
                }
            }
            heading("Prescribed medicines")
            if a.input.medical.medications.isEmpty {
                Text("None entered.").font(.system(size: 10)).foregroundStyle(.secondary)
            } else {
                ForEach(a.input.medical.medications) { m in
                    HStack(alignment: .firstTextBaseline) {
                        Text([m.name, m.strength].filter { !$0.isEmpty }.joined(separator: " ")).font(.system(size: 9.5, weight: .semibold))
                        Spacer()
                        Text(m.schedule).font(.system(size: 9))
                    }
                }
            }
            heading("Doses logged", a.doses.count > 26 ? "latest 26 of \(a.doses.count); all doses are in the interactive report" : nil)
            if a.doses.isEmpty {
                Text("No doses logged in this period.").font(.system(size: 10)).foregroundStyle(.secondary)
            } else {
                Grid(alignment: .leading, horizontalSpacing: 14, verticalSpacing: 2) {
                    ForEach(a.doses.suffix(26), id: \.takenAt) { d in
                        GridRow {
                            Text(d.takenAt.formatted(.dateTime.weekday(.abbreviated).day().month(.abbreviated).hour().minute()))
                            Text(d.label)
                            Text(d.tags.map(\.title).joined(separator: ", ")).foregroundStyle(.secondary)
                        }
                        .font(.system(size: 8.5))
                    }
                }
            }
        }
    }
}

private struct LivePage: View {
    let a: ReportAnalysis
    let s: LiveTremor.Session

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            heading("Live recording", "\(s.start.formatted(date: .abbreviated, time: .standard)) · \(Duration.seconds(s.duration).formatted(.time(pattern: .minuteSecond)))")
            HStack(spacing: 6) {
                stat(s.medianFrequency.map { $0.formatted(.number.precision(.fractionLength(1))) + " Hz" } ?? "–", "typical frequency")
                stat(s.medianIntensity.map { "\(Int($0.rounded())) mg" } ?? "–", "typical intensity")
                stat("\(s.scores.filter { $0.result?.status == .ok }.count) of \(s.scores.count)", "windows scored")
            }
            heading("Whole recording", "milli-g, high-pass filtered")
            wave(TremorReportView.downsample(s.signal, to: 1400), height: 120)
            heading("First 5 seconds", "individual tremor cycles")
            wave(TremorReportView.downsample(Array(s.signal.prefix(Int(5 * LiveTremor.rate))), to: 1000), height: 110)
            if !a.spectrum.isEmpty {
                heading("Frequency spectrum", "relative power; the peak is the tremor frequency")
                Chart(a.spectrum, id: \.hz) { p in
                    AreaMark(x: .value("Hz", p.hz), y: .value("Power", p.power)).foregroundStyle(.indigo.opacity(0.15))
                    LineMark(x: .value("Hz", p.hz), y: .value("Power", p.power)).foregroundStyle(.indigo)
                }
                .chartXScale(domain: 1...15)
                .chartXAxis { AxisMarks(values: [2, 4, 6, 8, 10, 12, 14]) }
                .chartYAxis(.hidden)
                .frame(height: 100)
            }
            heading("10-second windows")
            VStack(alignment: .leading, spacing: 1) {
                ForEach(s.scores.prefix(24)) { w in
                    HStack {
                        Text(w.at.formatted(date: .omitted, time: .standard)).frame(width: 80, alignment: .leading)
                        Text(ReportText.scoreText(w))
                    }
                    .font(.system(size: 8.5).monospacedDigit())
                }
            }
        }
    }

    private func wave(_ pts: [(t: Double, v: Double)], height: CGFloat) -> some View {
        let peak = max(10, (pts.map { abs($0.v) }.max() ?? 0) * 1.1)
        return Chart(pts, id: \.t) { p in
            LineMark(x: .value("s", p.t), y: .value("mg", p.v)).lineStyle(StrokeStyle(lineWidth: 0.5)).foregroundStyle(.red)
        }
        .chartYScale(domain: -peak...peak)
        .chartXAxisLabel("seconds")
        .frame(height: height)
    }
}

enum TremorReportView {
    /// Keeps the shape of a long signal: for each bucket, the sample furthest from zero.
    static func downsample(_ x: [Double], to n: Int, rate: Double = LiveTremor.rate) -> [(t: Double, v: Double)] {
        guard x.count > n else { return x.enumerated().map { (Double($0.offset) / rate, $0.element) } }
        let size = Double(x.count) / Double(n)
        return (0..<n).map { i in
            let lo = Int(Double(i) * size), hi = min(x.count, Int(Double(i + 1) * size))
            let v = x[lo..<max(hi, lo + 1)].max { abs($0) < abs($1) } ?? 0
            return (Double(lo) / rate, v)
        }
    }
}

// MARK: - Export

enum ReportExport {
    enum Kind { case pdf, image, html }

    /// Renders the report to a file in the temporary directory and returns its URL.
    @MainActor
    static func file(_ input: ReportInput, kind: Kind) -> URL? {
        let a = ReportAnalysis(input)
        let stamp = input.created.formatted(.iso8601.year().month().day().dateSeparator(.dash)) + "-"
            + input.created.formatted(.dateTime.hour(.twoDigits(amPM: .omitted)).minute(.twoDigits))
        let safeId = input.patientId.filter { $0.isLetter || $0.isNumber || $0 == "-" }
        let ext = switch kind { case .pdf: "pdf"; case .image: "png"; case .html: "html" }
        let url = FileManager.default.temporaryDirectory
            .appending(path: "Kineon-\(safeId)-\(stamp.replacingOccurrences(of: ":", with: "")).\(ext)")

        // A recording shorter than one scorable window (5 s) has nothing useful to show.
        let live = input.session.flatMap { $0.signal.count >= Int(5 * LiveTremor.rate) ? $0 : nil }
        let total = live == nil ? 3 : 4
        switch kind {
        case .html:
            return (try? HTMLReport.make(a).write(to: url, atomically: true, encoding: .utf8)) != nil ? url : nil
        case .image:
            let r = ImageRenderer(content: Page(a: a, number: 1, total: 1) { SummaryPage(a: a) })
            r.scale = 3
            guard let png = r.uiImage?.pngData(), (try? png.write(to: url)) != nil else { return nil }
            return url
        case .pdf:
            var box = CGRect(origin: .zero, size: pageSize)
            guard let ctx = CGContext(url as CFURL, mediaBox: &box, nil) else { return nil }
            func add(_ v: some View) {
                ImageRenderer(content: v).render { _, draw in
                    ctx.beginPDFPage(nil)
                    draw(ctx)
                    ctx.endPDFPage()
                }
            }
            add(Page(a: a, number: 1, total: total) { SummaryPage(a: a) })
            add(Page(a: a, number: 2, total: total) { PatternsPage(a: a) })
            add(Page(a: a, number: 3, total: total) { PatientPage(a: a) })
            if let live { add(Page(a: a, number: 4, total: total) { LivePage(a: a, s: live) }) }
            ctx.closePDF()
            return url
        }
    }
}

/// The system share sheet for a file.
struct ShareSheet: UIViewControllerRepresentable {
    let url: URL
    func makeUIViewController(context: Context) -> UIActivityViewController {
        UIActivityViewController(activityItems: [url], applicationActivities: nil)
    }
    func updateUIViewController(_ vc: UIActivityViewController, context: Context) {}
}

/// Splits readings into runs so chart lines don't join across long gaps with no data.
enum Gaps {
    static let maxGap: TimeInterval = 8 * 3600

    static func segments(_ times: [Date]) -> [Int] {
        var seg = 0
        return times.enumerated().map { i, t in
            if i > 0, t.timeIntervalSince(times[i - 1]) > maxGap { seg += 1 }
            return seg
        }
    }
}

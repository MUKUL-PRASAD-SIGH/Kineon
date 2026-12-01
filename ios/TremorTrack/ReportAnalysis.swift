// The numbers behind the doctor report, computed once and shared by the PDF and the interactive HTML report.
// Everything is descriptive (counts, averages, percentiles by time): it describes tremor, it doesn't diagnose.
import Foundation
import TremorKit

struct ReportInput {
    var patientName: String?
    var patientId: String
    var medical: MedicalInfo
    var points: [TimelinePoint]
    var doses: [DoseEvent]
    var usual: Double?
    var typicalHz: Double?
    var illustrative: Bool
    var session: LiveTremor.Session?
    var simulated: Bool
    /// The period the PDF covers. The HTML report carries all points and lets the doctor change the range.
    var periodStart: Date
    var periodEnd: Date
    var periodLabel: String
    var created = Date()
}

struct ReportAnalysis {
    struct Reading { let at: Date; let score: Double; let low: Double?; let high: Double?; let hz: Double?; let activity: String? }
    struct Day { let date: Date; let readings: Int; let refused: Int; let mean: Double?; let max: Double?; let aboveUsualPct: Double?; let doses: Int }
    struct Bin { let startMin: Int; let mean: Double; let count: Int }
    struct Hour { let day: Date; let hour: Int; let mean: Double; let count: Int }

    let input: ReportInput
    /// Scored readings in the period, oldest first.
    let readings: [Reading]
    let refusedCount: Int
    /// Why readings were refused, most common first, in plain words.
    let refusals: [(reason: String, count: Int)]
    let mean: Double?
    let median: Double?
    let p10: Double?
    let p90: Double?
    let minScore: Double?
    let maxScore: Double?
    let aboveUsualPct: Double?
    let medianHz: Double?
    let days: [Day]
    let heat: [Hour]
    let afterDose: [Bin]
    let doses: [DoseEvent]
    /// Power by frequency for the live recording, 1–15 Hz, normalised to the peak.
    let spectrum: [(hz: Double, power: Double)]

    init(_ input: ReportInput) {
        self.input = input
        let cal = Calendar.current
        let inPeriod = input.points.filter { $0.at >= input.periodStart && $0.at <= input.periodEnd }
        readings = inPeriod.compactMap { p in
            guard p.result.status == .ok, let s = p.result.tremorScore else { return nil }
            return Reading(at: p.at, score: s, low: p.result.bandLow, high: p.result.bandHigh,
                           hz: p.result.dominantHz, activity: p.result.activity?.rawValue)
        }.sorted { $0.at < $1.at }
        let refused = inPeriod.filter { $0.result.status != .ok }
        refusedCount = refused.count
        refusals = Dictionary(grouping: refused) { ScoreDisplay.reasonText($0.result.reason) }
            .map { ($0.key, $0.value.count) }.sorted { $0.1 > $1.1 }
        doses = input.doses.filter { $0.takenAt >= input.periodStart && $0.takenAt <= input.periodEnd }
            .sorted { $0.takenAt < $1.takenAt }

        let scores = readings.map(\.score).sorted()
        mean = scores.isEmpty ? nil : scores.reduce(0, +) / Double(scores.count)
        median = Self.percentile(scores, 0.5)
        p10 = Self.percentile(scores, 0.1)
        p90 = Self.percentile(scores, 0.9)
        minScore = scores.first
        maxScore = scores.last
        let usual = input.usual
        aboveUsualPct = usual.flatMap { u in
            scores.isEmpty ? nil : 100 * Double(scores.filter { UsualComparison(score: $0, baseline: u) == .higher }.count) / Double(scores.count)
        }
        medianHz = Self.percentile(readings.compactMap(\.hz).sorted(), 0.5)

        // Daily table.
        let byDay = Dictionary(grouping: inPeriod) { cal.startOfDay(for: $0.at) }
        let dosesByDay = Dictionary(grouping: doses) { cal.startOfDay(for: $0.takenAt) }
        days = Set(byDay.keys).union(dosesByDay.keys).sorted().map { d in
            let pts = byDay[d] ?? []
            let s = pts.compactMap { $0.result.status == .ok ? $0.result.tremorScore : nil }
            return Day(date: d, readings: s.count, refused: pts.count - s.count,
                       mean: s.isEmpty ? nil : s.reduce(0, +) / Double(s.count), max: s.max(),
                       aboveUsualPct: usual.flatMap { u in s.isEmpty ? nil : 100 * Double(s.filter { UsualComparison(score: $0, baseline: u) == .higher }.count) / Double(s.count) },
                       doses: dosesByDay[d]?.count ?? 0)
        }

        // Day × hour heatmap.
        let byHour = Dictionary(grouping: readings) { r in
            [cal.startOfDay(for: r.at).timeIntervalSince1970, Double(cal.component(.hour, from: r.at))]
        }
        heat = byHour.map { k, v in
            Hour(day: Date(timeIntervalSince1970: k[0]), hour: Int(k[1]),
                 mean: v.map(\.score).reduce(0, +) / Double(v.count), count: v.count)
        }.sorted { ($0.day, $0.hour) < ($1.day, $1.hour) }

        // Average score by 30-minute bins after the most recent dose, up to 6 hours.
        let doseTimes = input.doses.map(\.takenAt).sorted()
        var bins: [Int: [Double]] = [:]
        for r in readings {
            guard let last = doseTimes.last(where: { $0 <= r.at }) else { continue }
            let m = Int(r.at.timeIntervalSince(last) / 60)
            if m < 360 { bins[m / 30 * 30, default: []].append(r.score) }
        }
        afterDose = bins.map { Bin(startMin: $0.key, mean: $0.value.reduce(0, +) / Double($0.value.count), count: $0.value.count) }
            .sorted { $0.startMin < $1.startMin }

        spectrum = input.session.map { Self.spectrum($0.signal, rate: LiveTremor.rate) } ?? []
    }

    static func percentile(_ sorted: [Double], _ q: Double) -> Double? {
        guard !sorted.isEmpty else { return nil }
        let i = q * Double(sorted.count - 1)
        let lo = Int(i.rounded(.down)), hi = Int(i.rounded(.up))
        return sorted[lo] + (sorted[hi] - sorted[lo]) * (i - Double(lo))
    }

    /// Averaged power spectrum of a long signal (4-second Hann-windowed segments, half overlap), 1–15 Hz.
    static func spectrum(_ x: [Double], rate: Double) -> [(hz: Double, power: Double)] {
        let n = Int(4 * rate)
        guard x.count >= n else { return [] }
        let hann = (0..<n).map { 0.5 - 0.5 * cos(2 * .pi * Double($0) / Double(n - 1)) }
        let freqs = Array(stride(from: 1.0, through: 15.0, by: 0.25))
        var power = [Double](repeating: 0, count: freqs.count)
        var segments = 0
        var start = 0
        while start + n <= x.count, segments < 120 {
            let seg = Array(x[start..<start + n])
            let mean = seg.reduce(0, +) / Double(n)
            for (k, f) in freqs.enumerated() {
                var re = 0.0, im = 0.0
                let w = 2 * Double.pi * f / rate
                for i in 0..<n { let v = (seg[i] - mean) * hann[i]; re += v * cos(w * Double(i)); im += v * sin(w * Double(i)) }
                power[k] += re * re + im * im
            }
            segments += 1
            start += n / 2
        }
        let peak = power.max() ?? 1
        return zip(freqs, power).map { ($0, peak > 0 ? $1 / peak : 0) }
    }

    /// The medical summary lines a doctor needs first.
    var medicalLines: [(String, String)] {
        let m = input.medical
        var out: [(String, String)] = []
        if let d = m.diagnosis { out.append(("Diagnosis", d == .other && !m.diagnosisOther.isEmpty ? m.diagnosisOther : d.title)) }
        if let y = m.symptomsSinceYear { out.append(("Symptoms since", String(y))) }
        if let y = m.diagnosedYear { out.append(("Diagnosed", String(y))) }
        if let s = m.affectedSide { out.append(("Side most affected", s.title)) }
        if let h = m.dominantHand { out.append(("Writing hand", h.title)) }
        if let s = m.stage { out.append(("Stage (Hoehn & Yahr)", "\(s)")) }
        if m.hasDBS { out.append(("Deep brain stimulation", m.dbsSinceYear.map { "Since \($0)" } ?? "Yes")) }
        if let a = m.age { out.append(("Age", "\(a)")) }
        if let s = m.sex { out.append(("Sex", s.title)) }
        if !m.symptoms.isEmpty {
            out.append(("Symptoms", MedicalInfo.Symptom.allCases.filter(m.symptoms.contains).map(\.title).joined(separator: ", ")))
        }
        if !m.otherConditions.isEmpty { out.append(("Other conditions", m.otherConditions)) }
        if !m.allergies.isEmpty { out.append(("Allergies", m.allergies)) }
        return out
    }
}

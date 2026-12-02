// Home, laid out like the Health app's summary: the latest tremor reading, today's trend, the watch, and the test.
import SwiftUI
import TremorKit

struct TodayView: View {
    @Environment(AppModel.self) private var model
    @State private var loggingDose = false
    @State private var testing = false
    @State private var emergency = false
    @State private var decisions: [ModelDecision] = []

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: 14) {
                    Greeting(name: model.account?.firstName)
                    if let e = model.emergency.open { PatientEmergencyBanner(emergency: e) }
                    if model.pendingUploads > 0 { QueueRow() }
                    TremorCard()
                    if !decisions.isEmpty { ModelCheckCard(rows: decisions, onPhone: model.onDeviceDemo) }
                    if let week = WeekCompare(timeline: model.timeline) {
                        sectionTitle("Highlights")
                        WeekCard(week: week)
                    }
                    sectionTitle("Medication")
                    DoseCard(doses: model.timeline?.doses ?? [], next: model.medical.nextDose()) { loggingDose = true }
                    sectionTitle("Measure")
                    TestRow { testing = true }
                    WatchRow()
                    if model.timeline?.illustrative == true {
                        Label("Illustrative data from an invented demo patient.", systemImage: "info.circle")
                            .font(.footnote).foregroundStyle(.secondary).frame(maxWidth: .infinity).padding(.top, 12)
                    }
                    Disclaimer().padding(.top, model.timeline?.illustrative == true ? 0 : 16)
                }
                .padding(.horizontal, 16)
                .padding(.bottom, 24)
            }
            .headerWash()
            // The model check card's data: polled here, because a hidden card never starts its own task.
            .task(id: model.patientId) {
                while !Task.isCancelled {
                    if model.onDeviceDemo {
                        let picked = ModelCheckCard.pick(model.phoneDecisions)
                        let simRows = picked.filter { WatchWire.isSimulated($0.patientId) }.count
                        if simRows != decisions.filter({ WatchWire.isSimulated($0.patientId) }).count {
                            model.simLog("model card: \(picked.count) rows, \(simRows) simulated (held \(model.phoneDecisions.count))")
                        }
                        decisions = picked
                    } else if let api = model.api, let pid = model.patientId,
                              let r = try? await api.recentModelDecisions(patientId: pid, limit: 6) {
                        // The Simulate page's windows are scored under their own id; show them alongside, marked.
                        let sim = (try? await api.recentModelDecisions(patientId: WatchWire.simulatedPatientId(for: pid), limit: 6)) ?? []
                        decisions = ModelCheckCard.pick(r + sim)
                    }
                    try? await Task.sleep(for: .seconds(5))
                }
            }
            .navigationTitle("Summary")
            .toolbarTitleDisplayMode(.inline)
            .toolbar(removing: .title)
            .toolbar {
                ToolbarItem(placement: .topBarLeading) {
                    Button("Emergency", systemImage: "sos") { emergency = true }
                        .tint(.red)
                        .accessibilityLabel("Emergency call")
                }
                ToolbarItem(placement: .topBarTrailing) {
                    Button("Log dose", systemImage: "pills") { loggingDose = true }
                }
                ToolbarItem(placement: .topBarTrailing) { AppearanceMenu() }
            }
            .sheet(isPresented: $emergency) { EmergencyCallSheet() }
            .refreshable { await model.refresh() }
            .sheet(isPresented: $loggingDose) { DoseLogView() }
            .navigationDestination(isPresented: $testing) {
                if let pid = model.patientId, model.onDeviceDemo || model.api != nil {
                    PhoneTestView(patientId: pid, onDevice: model.onDeviceDemo) { w in try await model.scorePhoneTest(w) }
                }
            }
        }
    }

    private func sectionTitle(_ s: String) -> some View {
        Text(s).font(.title3.weight(.bold)).padding(.top, 10).padding(.leading, 4)
    }
}

/// "Good evening, Aniket" under today's date. Updates on the minute so it changes with the time of day.
private struct Greeting: View {
    let name: String?

    var body: some View {
        TimelineView(.everyMinute) { ctx in
            VStack(alignment: .leading, spacing: 2) {
                Text(ctx.date, format: .dateTime.weekday(.wide).day().month(.wide))
                    .font(.subheadline.weight(.semibold)).foregroundStyle(.secondary).textCase(.uppercase)
                Text(name.map { "\(Self.greeting(at: ctx.date)), \($0)" } ?? Self.greeting(at: ctx.date))
                    .font(.largeTitle.weight(.bold))
                    .lineLimit(2).minimumScaleFactor(0.8)
            }
            .padding(.leading, 4)
            .padding(.top, 4)
        }
    }

    static func greeting(at date: Date) -> String {
        switch Calendar.current.component(.hour, from: date) {
        case 5..<12: "Good morning"
        case 12..<17: "Good afternoon"
        default: "Good evening"
        }
    }
}

/// Live check of the backend's tremor model: the latest windows with the model's answer and probability next to the
/// rules. Shown only once the backend has decisions for this patient id; TodayView refreshes them every 5 s.
private struct ModelCheckCard: View {
    let rows: [ModelDecision]
    var onPhone = false

    /// Six rows, newest first, one per window. Simulated windows from the last 5 minutes always keep a place (up to
    /// three), so live readings arriving every 10 s cannot push the simulation off the card.
    static func pick(_ all: [ModelDecision], now: Date = .now) -> [ModelDecision] {
        var seen = Set<String>()
        let unique = all.sorted { $0.startedAt > $1.startedAt }.filter { seen.insert($0.id).inserted }
        let sims = unique.filter { WatchWire.isSimulated($0.patientId) && now.timeIntervalSince($0.startedAt) < 300 }
            .prefix(3)
        let real = unique.filter { !WatchWire.isSimulated($0.patientId) }.prefix(6 - sims.count)
        return (Array(sims) + real).sorted { $0.startedAt > $1.startedAt }
    }

    var body: some View {
                Card {
                    CardHeader(title: "Model check", symbol: "cpu", tint: .indigo,
                               detail: rows.first?.modelVersion ?? "Rules only")
                    VStack(spacing: 8) {
                        ForEach(rows.prefix(6)) { d in row(d) }
                    }
                    Text(onPhone ? "Decided on this iPhone by the tremor model, next to the rules. Simulated windows are marked and never saved."
                                 : "What the tremor model decided for the latest watch windows, next to the rules. For testing the model.")
                        .font(.caption).foregroundStyle(.secondary)
                }
    }

    private func row(_ d: ModelDecision) -> some View {
        let (name, tint) = Self.decision(d.decision)
        return HStack(spacing: 10) {
            Text(d.startedAt, format: .dateTime.hour().minute().second())
                .font(.subheadline.monospacedDigit()).foregroundStyle(.secondary)
            Text(name).font(.subheadline.weight(.semibold))
                .padding(.horizontal, 8).padding(.vertical, 3)
                .background(tint.opacity(0.16), in: .capsule).foregroundStyle(tint)
            if let p = d.probability {
                Text(p, format: .number.precision(.fractionLength(3))).font(.subheadline.monospacedDigit())
            }
            if WatchWire.isSimulated(d.patientId) {
                Text("Simulated").font(.caption2.bold()).foregroundStyle(.orange)
            }
            Spacer(minLength: 4)
            Text(d.rulesStatus == .ok ? "Rules \(Int((d.rulesScore ?? 0).rounded()))" : "Rules: refused")
                .font(.caption).foregroundStyle(.secondary)
        }
        .accessibilityElement(children: .combine)
    }

    static func decision(_ d: String) -> (String, Color) {
        switch d {
        case "tremor": ("Tremor", .red)
        case "not_tremor": ("Not tremor", .green)
        case "not_sure": ("Not sure", .orange)
        case "quality": ("Bad signal", .gray)
        default: ("Rules only", .gray)
        }
    }
}

/// The tremor model's answer for the reading on the Tremor card: the same numbers as the Model check card's top row.
private struct ModelLine: View {
    let decision: ModelDecision

    var body: some View {
        let (name, tint) = ModelCheckCard.decision(decision.decision)
        HStack(spacing: 8) {
            Image(systemName: "cpu").foregroundStyle(.indigo)
            Text("Model").font(.subheadline).foregroundStyle(.secondary)
            Text(name).font(.subheadline.weight(.semibold))
                .padding(.horizontal, 8).padding(.vertical, 3)
                .background(tint.opacity(0.16), in: .capsule).foregroundStyle(tint)
            if let p = decision.probability {
                Text("\(Int((p * 100).rounded()))% tremor-like").font(.subheadline.monospacedDigit())
            }
            Spacer(minLength: 4)
            Text(decision.rulesStatus == .ok ? "Rules \(Int((decision.rulesScore ?? 0).rounded()))" : "Rules: refused")
                .font(.caption).foregroundStyle(.secondary)
        }
        .accessibilityElement(children: .combine)
    }
}

/// An open guardian emergency on the patient's own Summary: who was told, and a "False alarm" button.
private struct PatientEmergencyBanner: View {
    @Environment(AppModel.self) private var model
    let emergency: Emergency
    @State private var asking = false
    @State private var failed = false

    private static let reasons = ["Brushing teeth", "Writing or typing", "Exercising", "Cooking or eating", "Shivering or cold",
                                  "Testing the app"]

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            Label((emergency.simulated ? "SIMULATED · " : "") + "Your guardian has been alerted", systemImage: "exclamationmark.triangle.fill")
                .font(.headline).foregroundStyle(.white)
            Text("Tremor-like movement since \(GuardianText.time(emergency.startedAt)) (\(GuardianText.measures(emergency))). "
                 + (model.emergency.shareLocation ? "Your location is shared with them until this ends." : "Your location is not shared."))
                .font(.subheadline).foregroundStyle(.white.opacity(0.9))
            Button { asking = true } label: {
                Text("It's a false alarm").font(.headline).frame(maxWidth: .infinity).padding(.vertical, 4)
            }
            .buttonStyle(.borderedProminent).tint(.white).foregroundStyle(.red)
            if failed { Text("Could not reach the server. Try again.").font(.footnote).foregroundStyle(.white) }
        }
        .padding(16)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(Color.red.gradient, in: .rect(cornerRadius: 22, style: .continuous))
        .confirmationDialog("What were you doing?", isPresented: $asking, titleVisibility: .visible) {
            ForEach(Self.reasons, id: \.self) { r in Button(r) { send(r) } }
            Button("Just tell them it's fine") { send(nil) }
        } message: {
            Text("Your guardian sees \"All clear\" and your answer.")
        }
    }

    private func send(_ reason: String?) {
        Task { failed = !(await model.emergency.falseAlarm(reason: reason, session: model.serverSession, api: model.serverAPI)) }
    }
}

/// The Calm Mode voice on the Tremor card: shown during a simulation, while it plays, or when it could not play.
/// It starts by itself after 3 tremor-like Simulate-page readings in a minute; this row also plays or stops it.
private struct CalmVoiceRow: View {
    @Environment(AppModel.self) private var model

    var body: some View {
        VStack(alignment: .leading, spacing: 4) {
            HStack {
                Label(model.calmVoicePlaying ? "Calm voice playing" : "Calm voice",
                      systemImage: model.calmVoicePlaying ? "speaker.wave.2.fill" : "speaker.wave.2")
                    .font(.subheadline.weight(.semibold))
                Spacer()
                if model.calmVoicePlaying {
                    Button("Stop") { model.stopCalmVoice() }.buttonStyle(.bordered)
                } else {
                    Button("Play") { Task { await model.playCalmVoice() } }.buttonStyle(.bordered)
                }
            }
            Text(model.calmVoiceNote ?? "A breathing guide, spoken by ElevenLabs. Breathe in with one tap, out with two.")
                .font(.caption).foregroundStyle(.secondary)
        }
        .padding(.top, 6)
    }
}

private struct TremorCard: View {
    @Environment(AppModel.self) private var model
    /// Ticks every 5 s so a simulated result leaves the card on time.
    @State private var now = Date()

    /// A Simulate-page result shows here, marked, for up to 2 minutes, until a newer live reading arrives: the newest
    /// reading always wins, so live tracking after a simulation shows straight away. Never saved.
    private var simulated: ScoreResult? {
        guard let r = model.simulatedLatest, let at = model.simulatedAt, now.timeIntervalSince(at) < 120,
              at > model.latestAt ?? .distantPast else { return nil }
        return r
    }

    var body: some View {
        let sim = simulated
        let display = sim.map { ScoreDisplay($0, source: .watch) }
            ?? model.latest.map { ScoreDisplay($0, source: model.latestSource ?? .watch) }
        Card {
            CardHeader(title: "Tremor", symbol: "waveform.path",
                       detail: sim != nil ? "Simulated" : model.latestAt?.formatted(date: .omitted, time: .standard))
            HStack(spacing: 20) {
                switch display {
                case let .score(v, _, _)? where sim != nil:
                    ScoreRing(score: v, tint: .orange)
                    VStack(alignment: .leading, spacing: 6) {
                        StatusPill(text: "Simulated signal", symbol: "waveform.badge.exclamationmark", tint: .orange)
                        if let hz = sim?.dominantHz {
                            Text("Detected as tremor · \(hz, specifier: "%.1f") Hz").font(.subheadline.weight(.semibold))
                        }
                        Text("From the watch's Simulate page. Not a real reading, not saved.")
                            .font(.caption).foregroundStyle(.secondary)
                    }
                case let .score(v, low, high)?:
                    let cmp = UsualComparison(score: v, baseline: model.usual)
                    ScoreRing(score: v, tint: cmp?.tint ?? .teal)
                    VStack(alignment: .leading, spacing: 8) {
                        if let cmp { StatusPill(text: cmp.short, symbol: cmp.symbol, tint: cmp.tint) }
                        if let low, let high {
                            detail("Likely range", "\(Int(low.rounded()))–\(Int(high.rounded()))")
                        }
                        if let usual = model.usual { detail("Your usual", "\(Int(usual.rounded()))") }
                    }
                case let .notEnoughData(reason)?:
                    // A window the model did not count: the rules' score, grey and labelled "rules", never a tremor score.
                    ScoreRing(score: rulesScore, tint: .gray, caption: rulesScore == nil ? "of 100" : "rules")
                    VStack(alignment: .leading, spacing: 6) {
                        Text("Not enough data").font(.headline)
                        Text(reason).font(.subheadline).foregroundStyle(.secondary)
                    }
                case nil:
                    ScoreRing(score: nil)
                    VStack(alignment: .leading, spacing: 6) {
                        Text("No readings yet").font(.headline)
                        Text("Take the 30-second test, or start tracking on your Apple Watch.")
                            .font(.subheadline).foregroundStyle(.secondary)
                    }
                }
                Spacer(minLength: 0)
            }
            .padding(.vertical, 4)
            .onChange(of: sim != nil) { _, shown in model.simLog("tremor card shows simulated: \(shown)") }
            .task {
                while !Task.isCancelled {
                    try? await Task.sleep(for: .seconds(5))
                    now = .now
                }
            }
            if sim != nil || model.calmVoicePlaying || model.calmVoiceNote != nil {
                CalmVoiceRow()
            }
            if sim == nil, let d = model.latestDecision, let at = model.latestAt, abs(d.startedAt.timeIntervalSince(at)) < 1 {
                ModelLine(decision: d)
            }
            if recent.count >= 2 {
                TrendChart(points: recent, usual: model.usual, doses: recentDoses).padding(.top, 6)
                HStack {
                    Text(recentLabel)
                    Spacer()
                    if model.usual != nil { Text("‒ ‒  Your usual") }
                }
                .font(.caption).foregroundStyle(.secondary)
            }
        }
    }

    /// The rules' score for the reading shown, when the model refused it (from the same window's model decision).
    private var rulesScore: Double? {
        guard simulated == nil, let d = model.latestDecision, let at = model.latestAt,
              abs(d.startedAt.timeIntervalSince(at)) < 1, d.rulesStatus == .ok else { return nil }
        return d.rulesScore
    }

    private func detail(_ title: String, _ value: String) -> some View {
        VStack(alignment: .leading, spacing: 0) {
            Text(title).font(.caption).foregroundStyle(.secondary)
            Text(value).font(.system(.title3, design: .rounded, weight: .semibold)).monospacedDigit()
        }
    }

    /// The 24 hours up to the latest reading, so a day without readings still shows the last ones.
    private var end: Date { model.latestAt.map { max($0, Date().addingTimeInterval(-86_400 * 30)) } ?? Date() }
    private var recent: [(at: Date, score: Double)] {
        (model.timeline?.points ?? [])
            .filter { $0.at > end.addingTimeInterval(-86_400) && $0.at <= end && $0.result.status == .ok }
            .compactMap { p in p.result.tremorScore.map { (p.at, $0) } }
            .sorted { $0.at < $1.at }
    }
    private var recentDoses: [Date] {
        (model.timeline?.doses ?? []).map(\.takenAt).filter { $0 > end.addingTimeInterval(-86_400) && $0 <= end }
    }
    private var recentLabel: String {
        Calendar.current.isDateInToday(end) ? "Last 24 hours" : "24 hours to \(end.formatted(.dateTime.weekday(.abbreviated).hour().minute()))"
    }
}

/// This week's average against last week's, as two bars (Health's highlight style).
private struct WeekCompare {
    let this: Double
    let last: Double

    init?(timeline: Timeline?) {
        guard let t = timeline else { return nil }
        let now = Date()
        func avg(_ from: Date, _ to: Date) -> Double? {
            let s = t.points.filter { $0.at >= from && $0.at < to && $0.result.status == .ok }.compactMap(\.result.tremorScore)
            return s.isEmpty ? nil : s.reduce(0, +) / Double(s.count)
        }
        let weekAgo = now.addingTimeInterval(-7 * 86_400)
        guard let a = avg(weekAgo, now), let b = avg(weekAgo.addingTimeInterval(-7 * 86_400), weekAgo) else { return nil }
        this = a; last = b
    }

    var cmp: UsualComparison? { UsualComparison(score: this, baseline: last) }
    var sentence: String {
        switch cmp {
        case .higher?: "Your tremor has been higher this week than last week."
        case .lower?: "Your tremor has been lower this week than last week."
        default: "Your tremor this week has been about the same as last week."
        }
    }
}

private struct WeekCard: View {
    let week: WeekCompare

    var body: some View {
        Card {
            CardHeader(title: "Tremor", symbol: "waveform.path", detail: "Weekly average")
            Text(week.sentence).font(.headline)
            VStack(spacing: 10) {
                bar("This week", week.this, tint: week.cmp?.tint ?? .teal)
                bar("Last week", week.last, tint: Color(.systemGray3))
            }
            .padding(.top, 4)
        }
    }

    private func bar(_ label: String, _ v: Double, tint: Color) -> some View {
        VStack(alignment: .leading, spacing: 4) {
            HStack(alignment: .firstTextBaseline, spacing: 4) {
                Text("\(Int(v.rounded()))").font(.system(.title2, design: .rounded, weight: .bold)).monospacedDigit()
                Text("avg").font(.caption).foregroundStyle(.secondary)
                Spacer()
                Text(label).font(.caption.weight(.medium)).foregroundStyle(.secondary)
            }
            GeometryReader { g in
                Capsule().fill(tint.gradient).frame(width: max(12, g.size.width * v / 100))
            }
            .frame(height: 10)
        }
    }
}

private struct DoseCard: View {
    let doses: [DoseEvent]
    let next: (name: String, at: Date)?
    let log: () -> Void

    private var today: [DoseEvent] {
        doses.filter { Calendar.current.isDateInToday($0.takenAt) }.sorted { $0.takenAt < $1.takenAt }
    }

    var body: some View {
        Card {
            HStack(spacing: 12) {
                IconTile(symbol: "pills.fill", tint: .indigo)
                VStack(alignment: .leading, spacing: 1) {
                    if let last = today.last {
                        Text(last.label).font(.headline)
                        Text("Last taken \(last.takenAt.shortAgo.lowercased())").font(.subheadline).foregroundStyle(.secondary)
                    } else {
                        Text("No dose logged today").font(.headline)
                        Text("Logging doses shows how tremor follows them").font(.subheadline).foregroundStyle(.secondary)
                    }
                }
                Spacer(minLength: 4)
                Button("Log", systemImage: "plus", action: log)
                    .labelStyle(.iconOnly)
                    .buttonStyle(.glassProminent)
                    .tint(.indigo)
                    .accessibilityLabel("Log dose")
            }
            DayStrip(doses: today.map(\.takenAt)).padding(.top, 6)
            if let next {
                Divider()
                HStack {
                    Label("Next", systemImage: "clock").foregroundStyle(.secondary)
                    Spacer()
                    Text("\(next.name) at \(next.at.formatted(date: .omitted, time: .shortened))").fontWeight(.medium)
                }
                .font(.subheadline)
            }
            if let tags = today.last?.tags, !tags.isEmpty {
                Text(tags.map(\.title).joined(separator: " · ")).font(.footnote).foregroundStyle(.secondary)
            }
        }
    }
}

/// Today from midnight to midnight, with a dot per dose and a marker for now.
private struct DayStrip: View {
    let doses: [Date]

    var body: some View {
        let start = Calendar.current.startOfDay(for: Date())
        VStack(spacing: 4) {
            GeometryReader { g in
                let x = { (d: Date) in g.size.width * min(1, max(0, d.timeIntervalSince(start) / 86_400)) }
                ZStack(alignment: .leading) {
                    Capsule().fill(Color(.systemFill)).frame(height: 6)
                    Capsule().fill(Color.indigo.opacity(0.25)).frame(width: x(Date()), height: 6)
                    ForEach(doses, id: \.self) { d in
                        Circle().fill(.indigo).frame(width: 14, height: 14)
                            .overlay(Circle().stroke(Color(.secondarySystemGroupedBackground), lineWidth: 2.5))
                            .offset(x: x(d) - 7)
                    }
                }
                .frame(height: 14)
            }
            .frame(height: 14)
            HStack {
                Text("12 am"); Spacer(); Text("6 am"); Spacer(); Text("12 pm"); Spacer(); Text("6 pm"); Spacer(); Text("12 am")
            }
            .font(.caption2).foregroundStyle(.tertiary)
        }
        .accessibilityElement(children: .ignore)
        .accessibilityLabel("\(doses.count) doses today")
    }
}

/// A tappable row like the ones in Health's "Get More from Health" section.
private struct RowCard: View {
    let symbol: String
    let tint: Color
    let title: String
    let subtitle: String
    var showsChevron = true

    var body: some View {
        HStack(spacing: 14) {
            IconTile(symbol: symbol, tint: tint)
            VStack(alignment: .leading, spacing: 2) {
                Text(title).font(.body.weight(.medium)).foregroundStyle(.primary)
                Text(subtitle).font(.footnote).foregroundStyle(.secondary)
            }
            Spacer(minLength: 8)
            if showsChevron {
                Image(systemName: "chevron.right").font(.footnote.weight(.semibold)).foregroundStyle(.tertiary)
            }
        }
        .padding(16)
        .background(Color(.secondarySystemGroupedBackground), in: .rect(cornerRadius: 22, style: .continuous))
        .contentShape(.rect)
    }
}

private struct TestRow: View {
    let action: () -> Void
    var body: some View {
        Button(action: action) {
            RowCard(symbol: "hand.raised.fill", tint: .teal, title: "30-second tremor test",
                    subtitle: "Rest your arm and hold the phone")
        }
        .buttonStyle(.plain)
    }
}

private struct WatchRow: View {
    @Environment(AppModel.self) private var model

    var body: some View {
        let w = model.watch
        let subtitle: String =
            if !w.paired { "Pair an Apple Watch to measure through the day" }
            else if !w.watchAppInstalled { "Install Kineon from the Watch app" }
            else if let last = model.lastWatchWindowAt { "Last reading \(last.shortAgo.lowercased())" }
            else if w.reachable { "Connected. Start tracking on the watch." }
            else { "Not in range. Readings are kept on the watch." }
        RowCard(symbol: "applewatch", tint: w.watchAppInstalled ? .green : .gray,
                title: "Apple Watch", subtitle: subtitle, showsChevron: false)
    }
}

private struct QueueRow: View {
    @Environment(AppModel.self) private var model

    var body: some View {
        HStack(spacing: 12) {
            Image(systemName: "arrow.triangle.2.circlepath").foregroundStyle(.orange)
            VStack(alignment: .leading, spacing: 1) {
                Text("\(model.pendingUploads) waiting to upload").font(.subheadline.weight(.semibold))
                Text("Saved on this iPhone. They'll send when the server is back.").font(.caption).foregroundStyle(.secondary)
            }
            Spacer()
            Button("Retry") { Task { await model.sendPending() } }
                .buttonStyle(.glass)
                .controlSize(.small)
        }
        .padding(14)
        .background(Color(.secondarySystemGroupedBackground), in: .rect(cornerRadius: 22, style: .continuous))
    }
}

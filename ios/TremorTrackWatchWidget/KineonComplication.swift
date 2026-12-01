// A watch-face complication for Kineon. watchOS gives apps with a complication on the active face a larger
// background-refresh budget, which keeps all-day recording renewed and collected. It is static (no shared data,
// so no App Group is needed on a free developer account); tapping it opens Kineon.
import SwiftUI
import WidgetKit

struct KineonEntry: TimelineEntry { let date: Date }

struct KineonProvider: TimelineProvider {
    func placeholder(in context: Context) -> KineonEntry { KineonEntry(date: .now) }
    func getSnapshot(in context: Context, completion: @escaping (KineonEntry) -> Void) { completion(KineonEntry(date: .now)) }
    func getTimeline(in context: Context, completion: @escaping (Timeline<KineonEntry>) -> Void) {
        completion(Timeline(entries: [KineonEntry(date: .now)], policy: .never))
    }
}

struct KineonComplicationView: View {
    @Environment(\.widgetFamily) private var family

    var body: some View {
        switch family {
        case .accessoryRectangular:
            HStack(spacing: 6) {
                Image(systemName: "waveform.path").font(.title3.weight(.semibold)).foregroundStyle(.teal)
                VStack(alignment: .leading, spacing: 0) {
                    Text("Kineon").font(.headline)
                    Text("Tremor tracking").font(.caption2).foregroundStyle(.secondary)
                }
            }
            .containerBackground(.clear, for: .widget)
        case .accessoryInline:
            Label("Kineon", systemImage: "waveform.path")
                .containerBackground(.clear, for: .widget)
        case .accessoryCorner:
            Image(systemName: "waveform.path").font(.title2.weight(.semibold))
                .widgetLabel("Kineon")
                .containerBackground(.clear, for: .widget)
        default:
            ZStack {
                AccessoryWidgetBackground()
                Image(systemName: "waveform.path").font(.title2.weight(.semibold))
            }
            .widgetAccentable()
            .containerBackground(.clear, for: .widget)
        }
    }
}

@main
struct KineonComplication: Widget {
    var body: some WidgetConfiguration {
        StaticConfiguration(kind: "KineonComplication", provider: KineonProvider()) { _ in KineonComplicationView() }
            .configurationDisplayName("Kineon")
            .description("Opens Kineon and keeps all-day recording up to date.")
            .supportedFamilies([.accessoryCircular, .accessoryCorner, .accessoryRectangular, .accessoryInline])
    }
}

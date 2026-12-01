// The emergency, full screen: what happened and since when, the patient's location on a map, calls, and the
// guardian's answer. Turns into "All clear" when the patient says it was a false alarm. Always says SIMULATED.
import MapKit
import SwiftUI
import TremorKit

struct EmergencyView: View {
    @Environment(GuardianStore.self) private var store
    @Environment(\.openURL) private var openURL
    let close: () -> Void
    @State private var answering = false

    var body: some View {
        let e = store.live?.emergency
        let open = e?.state == .open
        ScrollView {
            VStack(alignment: .leading, spacing: 16) {
                HStack {
                    if e?.simulated == true {
                        Text("SIMULATED").font(.headline).padding(.horizontal, 10).padding(.vertical, 4)
                            .background(.white, in: .capsule).foregroundStyle(.orange)
                    }
                    Spacer()
                    Button("Close", action: close).buttonStyle(.bordered).tint(.white)
                }
                Image(systemName: open ? "exclamationmark.triangle.fill" : "checkmark.circle.fill").font(.system(size: 54))
                Text(open ? "Check on \(store.name)" : "All clear: \(store.name)").font(.largeTitle.weight(.bold))
                if let e {
                    if open {
                        Text("Tremor-like movement since \(GuardianText.time(e.startedAt)), last at \(GuardianText.time(e.lastSeenAt)).")
                            .font(.title3)
                        Text(GuardianText.measures(e).capitalizedFirst).font(.headline)
                    } else {
                        Text(GuardianText.allClearLine(e, patientName: store.name)).font(.title3)
                    }
                    if open { location(e) }
                }
                if open {
                    VStack(spacing: 10) {
                        if let phone = callable(store.patientPhone) {
                            big("Call \(store.name)", "phone.fill", .white, .green) { openURL(phone) }
                        }
                        let number = GuardianText.emergencyNumber(region: Locale.current.region?.identifier)
                        big("Call emergency services (\(number))", "staroflife.fill", .white, .red.opacity(0.6)) {
                            if let url = URL(string: "tel://\(number)") { openURL(url) }
                        }
                        big("I checked on them", "checkmark.bubble.fill", .red, .white) { answering = true }
                    }
                }
                Text("Kineon tracks tremor and never diagnoses.").font(.footnote).opacity(0.8)
            }
            .padding(20)
            .foregroundStyle(.white)
        }
        .background { Rectangle().fill((open ? Color.red : Color.green).gradient).ignoresSafeArea() }
        .confirmationDialog("What did you find?", isPresented: $answering, titleVisibility: .visible) {
            Button("It was tremor") { Task { _ = await store.answer("confirmed") } }
            Button("It was a false alarm") { Task { _ = await store.answer("false_alarm") } }
        } message: {
            Text("Your answer is saved for their doctor.")
        }
    }

    @ViewBuilder private func location(_ e: Emergency) -> some View {
        if let l = e.location {
            let point = CLLocationCoordinate2D(latitude: l.latitude, longitude: l.longitude)
            VStack(alignment: .leading, spacing: 8) {
                Map(initialPosition: .region(MKCoordinateRegion(center: point, latitudinalMeters: 600, longitudinalMeters: 600))) {
                    Marker(store.name, systemImage: "figure.stand", coordinate: point).tint(.red)
                }
                .frame(height: 220)
                .clipShape(.rect(cornerRadius: 16, style: .continuous))
                Text("\(GuardianText.place(l)), at \(GuardianText.time(l.at))").font(.footnote)
                big("Open in Maps", "map.fill", .red, .white) {
                    let q = store.name.addingPercentEncoding(withAllowedCharacters: .urlQueryAllowed) ?? ""
                    if let url = URL(string: "http://maps.apple.com/?ll=\(l.latitude),\(l.longitude)&q=\(q)") { openURL(url) }
                }
            }
        } else {
            Label("\(store.name) has not shared a location.", systemImage: "location.slash").font(.subheadline)
        }
    }

    private func big(_ title: String, _ symbol: String, _ fg: Color, _ bg: Color, action: @escaping () -> Void) -> some View {
        Button(action: action) {
            Label(title, systemImage: symbol).font(.headline).frame(maxWidth: .infinity).padding(.vertical, 12)
                .foregroundStyle(fg).background(bg, in: .rect(cornerRadius: 14, style: .continuous))
        }
    }
}

private extension String {
    var capitalizedFirst: String { prefix(1).uppercased() + dropFirst() }
}

// The landing page: two big icons side by side in the centre, Patient and Guardian. Each starts its own sign-in.
import SwiftUI

struct RoleChooserView: View {
    let signUp: Bool
    let switchMode: () -> Void
    let pick: (AppModel.Role) -> Void

    var body: some View {
        VStack(spacing: 0) {
            Image("Logo")
                .resizable().scaledToFit()
                .frame(width: 132, height: 132)
                .clipShape(.rect(cornerRadius: 30, style: .continuous))
                .shadow(color: .black.opacity(0.12), radius: 14, y: 6)
                .padding(.bottom, 16)
                .accessibilityLabel("Kineon logo")
            Text("Kineon").font(.largeTitle.weight(.bold))
            Text(signUp ? "Sign up as" : "Log in as").foregroundStyle(.secondary).padding(.top, 6).padding(.bottom, 36)
            HStack(spacing: 20) {
                tile("Patient", "person.fill", .teal) { pick(.patient) }
                tile("Guardian", "shield.lefthalf.filled", .indigo) { pick(.guardian) }
            }
            Button(signUp ? "Already have an account? Log in" : "No account? Sign up", action: switchMode)
                .font(.subheadline.weight(.semibold)).padding(.top, 28)
            Disclaimer().padding(.top, 24)
        }
        .padding(.horizontal, 24)
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .headerWash()
        .appearanceOverlay()
    }

    private func tile(_ title: String, _ symbol: String, _ tint: Color, action: @escaping () -> Void) -> some View {
        Button(action: action) {
            VStack(spacing: 12) {
                IconTile(symbol: symbol, tint: tint, size: 96)
                    .shadow(color: tint.opacity(0.3), radius: 14, y: 6)
                Text(title).font(.title3.weight(.semibold)).foregroundStyle(.primary)
            }
            .frame(width: 140)
            .padding(8)
            .contentShape(.rect)
        }
        .buttonStyle(.plain)
        .accessibilityLabel(title)
    }
}

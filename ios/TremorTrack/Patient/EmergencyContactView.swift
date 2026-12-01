// Adding and editing an emergency contact, typed in or picked from Contacts.
// The contacts are part of MedicalInfo, so they also show in Medical Details. Kept on this iPhone only.
import Contacts
import ContactsUI
import SwiftUI

struct EmergencyContactEditor: View {
    @State var contact: EmergencyContact
    let isNew: Bool
    let save: (EmergencyContact) -> Void
    var delete: (() -> Void)? = nil

    @Environment(\.dismiss) private var dismiss
    @State private var picking = false

    private static let relationships = ["Daughter", "Son", "Wife", "Husband", "Partner", "Mother", "Father",
                                        "Sister", "Brother", "Friend", "Carer", "Neighbour"]

    var body: some View {
        NavigationStack {
            Form {
                Section {
                    Button("Choose from Contacts", systemImage: "person.crop.circle.badge.plus") { picking = true }
                }

                Section {
                    TextField("Name", text: $contact.name).textContentType(.name)
                    HStack {
                        TextField("Relationship", text: $contact.relationship)
                        Menu {
                            ForEach(Self.relationships, id: \.self) { r in Button(r) { contact.relationship = r } }
                        } label: {
                            Image(systemName: "chevron.up.chevron.down").font(.footnote.weight(.semibold))
                        }
                        .accessibilityLabel("Choose relationship")
                    }
                    TextField("Phone", text: $contact.phone)
                        .textContentType(.telephoneNumber).keyboardType(.phonePad)
                } footer: {
                    if let problem { Text(problem).foregroundStyle(.red) }
                    else { Text("Kept on this iPhone only. Shown in Medical Details with a button to call.") }
                }

                if let delete {
                    Section {
                        Button("Remove Contact", role: .destructive) { delete(); dismiss() }
                    }
                }
            }
            .navigationTitle(isNew ? "New Contact" : "Edit Contact")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button("Cancel", systemImage: "xmark") { dismiss() } }
                ToolbarItem(placement: .confirmationAction) {
                    Button("Save", systemImage: "checkmark") {
                        contact.name = contact.name.trimmingCharacters(in: .whitespaces)
                        contact.relationship = contact.relationship.trimmingCharacters(in: .whitespaces)
                        contact.phone = contact.phone.trimmingCharacters(in: .whitespaces)
                        save(contact)
                        dismiss()
                    }
                    .disabled(problem != nil)
                }
            }
            .sheet(isPresented: $picking) {
                ContactPicker { name, phone in
                    contact.name = name
                    if let phone { contact.phone = phone }
                }
                .ignoresSafeArea()
            }
        }
    }

    private var problem: String? {
        if contact.name.trimmingCharacters(in: .whitespaces).isEmpty { return "Enter a name." }
        let digits = contact.phone.filter(\.isNumber)
        if digits.count < 6 || digits.count > 15 { return "Enter a phone number." }
        return nil
    }
}

/// The system contact picker. It needs no Contacts permission: the person chooses what to share.
struct ContactPicker: UIViewControllerRepresentable {
    let picked: (String, String?) -> Void

    func makeCoordinator() -> Coordinator { Coordinator(picked: picked) }

    func makeUIViewController(context: Context) -> CNContactPickerViewController {
        let vc = CNContactPickerViewController()
        vc.delegate = context.coordinator
        vc.displayedPropertyKeys = [CNContactPhoneNumbersKey]
        vc.predicateForEnablingContact = NSPredicate(format: "phoneNumbers.@count > 0")
        vc.predicateForSelectionOfContact = NSPredicate(format: "phoneNumbers.@count == 1")
        return vc
    }

    func updateUIViewController(_ vc: CNContactPickerViewController, context: Context) {}

    final class Coordinator: NSObject, CNContactPickerDelegate {
        let picked: (String, String?) -> Void
        init(picked: @escaping (String, String?) -> Void) { self.picked = picked }

        /// Tapping a contact with one number picks it; with several, the person taps the number they want.
        func contactPicker(_ picker: CNContactPickerViewController, didSelect contact: CNContact) {
            picked(Self.name(contact), contact.phoneNumbers.first?.value.stringValue)
        }

        func contactPicker(_ picker: CNContactPickerViewController, didSelect property: CNContactProperty) {
            picked(Self.name(property.contact), (property.value as? CNPhoneNumber)?.stringValue)
        }

        static func name(_ c: CNContact) -> String {
            CNContactFormatter.string(from: c, style: .fullName) ?? [c.givenName, c.familyName].joined(separator: " ")
        }
    }
}

/// The SOS screen: large buttons to call each emergency contact straight away, and the local emergency number.
/// Calls go through the phone's dialer; Kineon never contacts anyone by itself.
struct EmergencyCallSheet: View {
    @Environment(AppModel.self) private var model
    @Environment(\.dismiss) private var dismiss
    @State private var adding = false

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(spacing: 14) {
                    VStack(spacing: 6) {
                        Image(systemName: "sos.circle.fill")
                            .font(.system(size: 56)).foregroundStyle(.red)
                        Text("Emergency").font(.largeTitle.weight(.bold))
                        Text("Tap a name to call straight away.").foregroundStyle(.secondary)
                    }
                    .padding(.bottom, 8)

                    if model.medical.emergencyContacts.isEmpty {
                        VStack(spacing: 10) {
                            Text("You haven't added an emergency contact yet.")
                                .foregroundStyle(.secondary).multilineTextAlignment(.center)
                            Button("Add Emergency Contact", systemImage: "plus") { adding = true }
                                .buttonStyle(.glass).controlSize(.large)
                        }
                        .padding(.vertical, 12)
                    }

                    ForEach(model.medical.emergencyContacts) { c in
                        if let url = MedicalDetailsView.callURL(c.phone) {
                            Link(destination: url) {
                                HStack(spacing: 14) {
                                    Text(String(c.name.prefix(1)).uppercased())
                                        .font(.title2.weight(.semibold))
                                        .frame(width: 52, height: 52)
                                        .background(.white.opacity(0.25), in: .circle)
                                    VStack(alignment: .leading, spacing: 2) {
                                        Text(c.name).font(.title3.weight(.semibold))
                                        Text([c.relationship, c.phone].filter { !$0.isEmpty }.joined(separator: " · "))
                                            .font(.subheadline).opacity(0.85)
                                    }
                                    Spacer(minLength: 0)
                                    Image(systemName: "phone.fill").font(.title2)
                                }
                                .foregroundStyle(.white)
                                .padding(16)
                                .frame(maxWidth: .infinity)
                                .background(Color.green.gradient, in: .rect(cornerRadius: 22, style: .continuous))
                            }
                            .accessibilityLabel("Call \(c.name)")
                        }
                    }

                    Link(destination: URL(string: "tel:\(Self.emergencyNumber)")!) {
                        HStack(spacing: 14) {
                            Image(systemName: "staroflife.fill").font(.title2)
                                .frame(width: 52, height: 52)
                                .background(.white.opacity(0.25), in: .circle)
                            VStack(alignment: .leading, spacing: 2) {
                                Text("Call \(Self.emergencyNumber)").font(.title3.weight(.semibold))
                                Text("Emergency services").font(.subheadline).opacity(0.85)
                            }
                            Spacer(minLength: 0)
                            Image(systemName: "phone.fill").font(.title2)
                        }
                        .foregroundStyle(.white)
                        .padding(16)
                        .frame(maxWidth: .infinity)
                        .background(Color.red.gradient, in: .rect(cornerRadius: 22, style: .continuous))
                    }
                    .accessibilityLabel("Call emergency services, \(Self.emergencyNumber)")
                    .padding(.top, 8)

                    Text("Calls are made from your phone. Kineon doesn't contact anyone automatically.")
                        .font(.footnote).foregroundStyle(.secondary).multilineTextAlignment(.center)
                        .padding(.top, 6)
                }
                .padding(20)
            }
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button("Close", systemImage: "xmark") { dismiss() } }
            }
            .sheet(isPresented: $adding) {
                EmergencyContactEditor(contact: EmergencyContact(), isNew: true) { model.saveEmergencyContact($0) }
            }
        }
    }

    /// The emergency number for the phone's region: 112 in India and most of Europe.
    static var emergencyNumber: String {
        switch Locale.current.region?.identifier {
        case "US", "CA": "911"
        case "GB": "999"
        case "AU": "000"
        default: "112"
        }
    }
}

// Sign-up step 1 of 2: the medical details Kineon needs before tracking starts.
// Required: date of birth, writing hand, diagnosis, side most affected, and one emergency contact.
// Optional here (and editable later in Medical Details): sex, year symptoms started, medicines.
import SwiftUI

struct HealthBasicsView: View {
    let next: () -> Void
    @Environment(AppModel.self) private var model
    @State private var draft = MedicalInfo()
    @State private var contact = EmergencyContact()
    @State private var loaded = false
    @State private var picking = false
    @State private var editingMedication: UUID?
    @State private var showProblems = false

    private static let years: [Int] = {
        let now = Calendar.current.component(.year, from: .now)
        return Array((now - 70)...now).reversed()
    }()

    var body: some View {
        Form {
            Section {
                VStack(alignment: .leading, spacing: 6) {
                    Text("STEP 1 OF 2").font(.caption.weight(.semibold)).foregroundStyle(.secondary)
                    Text("About your health").font(.largeTitle.weight(.bold))
                    Text("Your neurologist and family need these. Everything stays on this iPhone, and you can change it later in Account.")
                        .foregroundStyle(.secondary)
                }
                .listRowBackground(Color.clear)
                .listRowInsets(EdgeInsets(top: 8, leading: 4, bottom: 4, trailing: 4))
            }

            Section {
                if let birth = draft.birthDate {
                    DatePicker(selection: Binding(get: { birth }, set: { draft.birthDate = $0 }),
                               in: ...Date.now, displayedComponents: .date) { required("Date of birth", true) }
                } else {
                    LabeledContent {
                        Button("Add") { draft.birthDate = Self.defaultBirth }
                    } label: { required("Date of birth", false) }
                }
                Picker("Sex", selection: $draft.sex) {
                    Text("Prefer not to say").tag(MedicalInfo.Sex?.none)
                    ForEach(MedicalInfo.Sex.allCases) { Text($0.title).tag(Optional($0)) }
                }
                VStack(alignment: .leading, spacing: 8) {
                    required("Hand you write with", draft.dominantHand != nil)
                    sidePicker($draft.dominantHand)
                }
            } header: { Text("About you") }

            Section {
                Picker(selection: $draft.diagnosis) {
                    Text("Choose").tag(MedicalInfo.Diagnosis?.none)
                    ForEach(MedicalInfo.Diagnosis.allCases) { Text($0.title).tag(Optional($0)) }
                } label: { required("Diagnosis", draft.diagnosis != nil) }
                if draft.diagnosis == .other {
                    TextField("Name of the condition", text: $draft.diagnosisOther)
                }
                VStack(alignment: .leading, spacing: 8) {
                    required("Side most affected by tremor", draft.affectedSide != nil)
                    sidePicker($draft.affectedSide)
                }
                Picker("Symptoms started", selection: $draft.symptomsSinceYear) {
                    Text("Not sure").tag(Int?.none)
                    ForEach(Self.years, id: \.self) { Text(String($0)).tag(Optional($0)) }
                }
            } header: { Text("Your condition") } footer: {
                Text("Choose \"Not diagnosed yet\" if you haven't been given a diagnosis.")
            }

            Section {
                Button("Choose from Contacts", systemImage: "person.crop.circle.badge.plus") { picking = true }
                TextField("Name", text: $contact.name).textContentType(.name)
                TextField("Relationship, e.g. Daughter", text: $contact.relationship)
                TextField("Phone", text: $contact.phone).textContentType(.telephoneNumber).keyboardType(.phonePad)
            } header: {
                required("Emergency contact", contactOK)
            } footer: {
                Text("Someone to call if you need help. You can add more later.")
            }

            Section {
                ForEach(draft.medications) { med in
                    Button {
                        editingMedication = med.id
                    } label: {
                        VStack(alignment: .leading, spacing: 2) {
                            Text([med.name, med.strength].filter { !$0.isEmpty }.joined(separator: " ")).foregroundStyle(.primary)
                            Text(med.schedule).font(.caption).foregroundStyle(.secondary)
                        }
                    }
                }
                .onDelete { draft.medications.remove(atOffsets: $0) }
                Button("Add a Medicine", systemImage: "plus.circle.fill") {
                    let m = Medication()
                    draft.medications.append(m)
                    editingMedication = m.id
                }
            } header: { Text("Medicines (optional)") } footer: {
                Text("Add the medicines you take and when, so dose reminders and charts line up. You can do this later.")
            }

            if showProblems, let missing {
                Section {
                    Label(missing, systemImage: "exclamationmark.circle.fill").foregroundStyle(.red)
                }
            }
        }
        .safeAreaInset(edge: .bottom) {
            Button {
                if missing == nil { save(); next() } else { withAnimation { showProblems = true } }
            } label: {
                Text("Continue").font(.headline).frame(maxWidth: .infinity).padding(.vertical, 6)
            }
            .buttonStyle(.glassProminent)
            .controlSize(.large)
            .padding(.horizontal, 24)
            .padding(.bottom, 8)
        }
        .navigationBarTitleDisplayMode(.inline)
        .toolbar { ToolbarItem(placement: .topBarTrailing) { AppearanceMenu() } }
        .sheet(isPresented: $picking) {
            ContactPicker { name, phone in
                contact.name = name
                if let phone { contact.phone = phone }
            }
            .ignoresSafeArea()
        }
        .sheet(item: Binding(get: { editingMedication.map(MedID.init) }, set: { editingMedication = $0?.id })) { m in
            if let i = draft.medications.firstIndex(where: { $0.id == m.id }) {
                NavigationStack {
                    MedicationEditor(med: $draft.medications[i])
                        .toolbar {
                            ToolbarItem(placement: .confirmationAction) {
                                Button("Done", systemImage: "checkmark") { editingMedication = nil }
                            }
                        }
                }
                .onDisappear { draft.medications.removeAll { $0.name.trimmingCharacters(in: .whitespaces).isEmpty } }
            }
        }
        .onAppear {
            guard !loaded else { return }
            loaded = true
            draft = model.medical
            if let first = draft.emergencyContacts.first { contact = first }
        }
    }

    private struct MedID: Identifiable { let id: UUID }

    private static var defaultBirth: Date { Calendar.current.date(byAdding: .year, value: -60, to: .now)! }

    private var contactOK: Bool {
        let digits = contact.phone.filter(\.isNumber)
        return !contact.name.trimmingCharacters(in: .whitespaces).isEmpty && (6...15).contains(digits.count)
    }

    /// The first thing still needed, in the order of the form.
    private var missing: String? {
        if draft.birthDate == nil { return "Set your date of birth." }
        if draft.dominantHand == nil { return "Choose the hand you write with." }
        if draft.diagnosis == nil { return "Choose your diagnosis, or \"Not diagnosed yet\"." }
        if draft.diagnosis == .other, draft.diagnosisOther.trimmingCharacters(in: .whitespaces).isEmpty {
            return "Enter the name of your condition."
        }
        if draft.affectedSide == nil { return "Choose the side most affected by tremor." }
        if !contactOK { return "Add an emergency contact with a name and phone number." }
        return nil
    }

    private func save() {
        var m = draft
        var c = contact
        c.name = c.name.trimmingCharacters(in: .whitespaces)
        c.phone = c.phone.trimmingCharacters(in: .whitespaces)
        c.relationship = c.relationship.trimmingCharacters(in: .whitespaces)
        if let i = m.emergencyContacts.firstIndex(where: { $0.id == c.id }) { m.emergencyContacts[i] = c }
        else { m.emergencyContacts.insert(c, at: 0) }
        m.medications.removeAll { $0.name.trimmingCharacters(in: .whitespaces).isEmpty }
        model.saveMedical(m)
    }

    /// A field label with a red dot until it's filled in.
    private func required(_ title: String, _ done: Bool) -> some View {
        HStack(spacing: 6) {
            Text(title)
            Image(systemName: done ? "checkmark.circle.fill" : "circle.fill")
                .font(.system(size: done ? 12 : 6))
                .foregroundStyle(done ? Color.green : .red)
                .accessibilityLabel(done ? "Done" : "Required")
        }
    }

    private func sidePicker(_ value: Binding<MedicalInfo.Side?>) -> some View {
        Picker("", selection: value) {
            ForEach(MedicalInfo.Side.allCases) { Text($0.title).tag(Optional($0)) }
        }
        .pickerStyle(.segmented)
        .labelsHidden()
    }
}

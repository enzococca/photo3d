import Photo3DCore
import SwiftUI

struct SessionDetailView: View {
    let sessionID: UUID
    @Environment(SessionStore.self) private var store

    var body: some View {
        if let session = store.session(id: sessionID) {
            List {
                LabeledContent("Foto", value: "\(session.photoCount)")
                LabeledContent("Qualità", value: session.preset.label)
                LabeledContent("Stato", value: session.localStatus.label)
            }
            .navigationTitle(session.name)
        } else {
            ContentUnavailableView("Sessione eliminata", systemImage: "trash")
        }
    }
}

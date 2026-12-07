import AppKit
import SwiftUI

@MainActor
final class FileSyncModel: ObservableObject {
    @Published private(set) var library = ""
    @Published private(set) var transfers: [SyncTransfer] = []
    @Published private(set) var notice = ""
    @Published private(set) var actionError = ""
    @Published private(set) var busy = false

    private let bridge = SyncBridge()

    func refresh(tailscale: URL?) async {
        guard !busy else { return }
        guard let tailscale else {
            notice = "Install and connect Tailscale to sync with your PC."
            return
        }
        busy = true
        await send(["action": "status"], tailscale: tailscale, polling: true)
    }

    func chooseFolder(for pc: WindowsPC?, tailscale: URL) {
        guard !busy else { return }
        busy = true
        let picker = NSOpenPanel()
        picker.canChooseFiles = false
        picker.canChooseDirectories = true
        picker.allowsMultipleSelection = false
        picker.prompt = pc == nil ? "Choose folder" : "Start sync"
        picker.message = pc.map { "Sync this folder and its subfolders both ways with \($0.name)." }
            ?? "Choose where new folders sent to this Mac will appear."
        if pc == nil, !library.isEmpty { picker.directoryURL = URL(fileURLWithPath: library, isDirectory: true) }
        guard picker.runModal() == .OK, let folder = picker.url else {
            busy = false
            return
        }
        guard (try? folder.resourceValues(forKeys: [.volumeIsLocalKey]).volumeIsLocal) != false else {
            busy = false
            actionError = "Choose a folder on this Mac or an attached drive."
            return
        }
        let command = pc.map { ["action": "share", "path": folder.path, "address": $0.address, "node": $0.id] }
            ?? ["action": "library", "path": folder.path]
        Task { await send(command, tailscale: tailscale) }
    }

    func stop(_ transfer: SyncTransfer, tailscale: URL) {
        guard !busy else { return }
        busy = true
        let alert = NSAlert()
        alert.messageText = "Stop \(transfer.name)?"
        alert.informativeText = "Files already copied onto either computer will stay there."
        alert.addButton(withTitle: "Stop transfer")
        alert.addButton(withTitle: "Cancel")
        guard alert.runModal() == .alertFirstButtonReturn else {
            busy = false
            return
        }
        Task { await send(["action": "stop", "id": transfer.id], tailscale: tailscale) }
    }

    private func send(_ values: [String: String], tailscale: URL, polling: Bool = false) async {
        defer { busy = false }
        do {
            let reply = try await bridge.request(values, tailscale: tailscale)
            if let library = reply.library { self.library = library }
            if let transfers = reply.transfers { self.transfers = transfers }
            if polling {
                notice = reply.error ?? reply.notice ?? ""
            } else {
                actionError = reply.error ?? ""
            }
        } catch {
            notice = "The sync service didn’t respond. Reopen Desk to Desk and try again."
        }
    }
}

@MainActor
struct FileSyncView: View {
    @ObservedObject var model: FileSyncModel
    let peers: [WindowsPC]
    let tailscale: URL?
    let refreshDevices: () async -> Void

    @State private var targetID = ""

    private var target: WindowsPC? { peers.first { $0.id == targetID && $0.online != false } }

    var body: some View {
        Form {
            Section("Send a folder") {
                Picker("Destination PC", selection: $targetID) {
                    Text(peers.isEmpty ? "No Windows PCs found" : "Choose a PC").tag("")
                    ForEach(peers) { pc in Text(pc.label).tag(pc.id) }
                }
                HStack {
                    Button("Sync folder…") {
                        if let target, let tailscale { model.chooseFolder(for: target, tailscale: tailscale) }
                    }
                    .buttonStyle(.borderedProminent)
                    .disabled(target == nil || tailscale == nil || model.busy)
                    Button("Refresh devices") { Task { await refreshDevices() } }
                }
                Text("Folder contents and subfolders sync both ways. Leave Desk to Desk open on both computers.")
                    .foregroundStyle(.secondary)
            }
            Section("Incoming files on this Mac") {
                Text(model.library.isEmpty ? "~/Desk to Desk" : model.library).textSelection(.enabled)
                Button("Change location…") {
                    if let tailscale { model.chooseFolder(for: nil, tailscale: tailscale) }
                }
                .disabled(tailscale == nil || model.busy)
            }
            Section("Transfers") {
                if !model.notice.isEmpty {
                    Text(model.notice).foregroundStyle(.secondary)
                }
                if !model.actionError.isEmpty {
                    Text(model.actionError).foregroundStyle(.secondary)
                }
                if model.transfers.isEmpty {
                    Text("No transfers yet. Start one here or send a folder from your PC.")
                        .foregroundStyle(.secondary)
                }
                ForEach(model.transfers) { transfer in
                    VStack(alignment: .leading, spacing: 7) {
                        Text(transfer.name).fontWeight(.semibold)
                        Text(transfer.status).foregroundStyle(.secondary)
                        HStack {
                            Button("Open folder") { NSWorkspace.shared.open(URL(fileURLWithPath: transfer.path)) }
                            Button("Stop transfer…") {
                                if let tailscale { model.stop(transfer, tailscale: tailscale) }
                            }
                            .disabled(tailscale == nil || model.busy)
                        }
                    }
                    .padding(.vertical, 4)
                }
            }
        }
        .formStyle(.grouped)
    }
}

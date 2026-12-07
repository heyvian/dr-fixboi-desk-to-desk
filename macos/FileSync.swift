import AppKit
import Darwin
import SwiftUI

struct SyncTransfer: Decodable, Identifiable, Sendable {
    let id: String
    let name: String
    let path: String
    let status: String
}

struct SyncReply: Decodable, Sendable {
    let library: String?
    let transfers: [SyncTransfer]?
    let notice: String?
    let error: String?
}

private actor SyncBridge {
    private var worker: Process?
    private var requestPipe: Pipe?
    private var replyPipe: Pipe?

    func request(_ values: [String: String], tailscale: URL) throws -> SyncReply {
        if worker?.isRunning != true {
            try start(tailscale: tailscale)
        }
        guard let input = requestPipe?.fileHandleForWriting, let output = replyPipe?.fileHandleForReading else {
            throw CocoaError(.executableLoad)
        }
        do {
            var message = try JSONEncoder().encode(values)
            message.append(10)
            try input.write(contentsOf: message)
            var line = Data()
            while let data = try output.read(upToCount: 8192), !data.isEmpty {
                line.append(data)
                if let newline = line.firstIndex(of: 10) {
                    return try JSONDecoder().decode(SyncReply.self, from: Data(line[..<newline]))
                }
            }
            throw CocoaError(.fileReadUnknown)
        } catch {
            close()
            throw error
        }
    }

    private func start(tailscale: URL) throws {
        close()
        guard let resources = Bundle.main.resourceURL else { throw CocoaError(.executableLoad) }
        #if arch(arm64)
        let architecture = "arm64"
        #else
        let architecture = "x86_64"
        #endif
        let process = Process()
        process.executableURL = resources.appendingPathComponent("Python/\(architecture)/python/bin/python3")
        process.arguments = ["-E", "-s", "-B", "-u", resources.appendingPathComponent("Sync/sync_worker.py").path,
                             resources.appendingPathComponent("Sync/syncthing").path, tailscale.path]
        let input = Pipe()
        let output = Pipe()
        fcntl(input.fileHandleForWriting.fileDescriptor, F_SETNOSIGPIPE, 1)
        process.standardInput = input
        process.standardOutput = output
        process.standardError = FileHandle.nullDevice
        try process.run()
        worker = process
        requestPipe = input
        replyPipe = output
    }

    private func close() {
        try? requestPipe?.fileHandleForWriting.close()
        try? replyPipe?.fileHandleForReading.close()
        worker = nil
        requestPipe = nil
        replyPipe = nil
    }
}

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

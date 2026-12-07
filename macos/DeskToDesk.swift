import AppKit
import SwiftUI

private enum SupportApp: String {
    case tailscale = "Tailscale"
    case rustDesk = "RustDesk"

    var identifiers: [String] {
        switch self {
        case .tailscale: return ["io.tailscale.ipn.macsys", "io.tailscale.ipn.macos"]
        case .rustDesk: return ["com.carriez.flutterHbb", "com.carriez.RustDesk", "com.carriez.rustdesk"]
        }
    }

    @MainActor var installedURL: URL? {
        let registered = identifiers.compactMap { NSWorkspace.shared.urlForApplication(withBundleIdentifier: $0) }
        let locations = [URL(fileURLWithPath: "/Applications"),
                         FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent("Applications")]
        let candidates = registered + locations.map { $0.appendingPathComponent("\(rawValue).app") }
        return candidates.first { url in
            guard let bundle = Bundle(url: url), let id = bundle.bundleIdentifier,
                  let executable = bundle.executableURL else { return false }
            return identifiers.contains(id) && FileManager.default.isExecutableFile(atPath: executable.path)
        }
    }

    var downloadURL: URL {
        if self == .tailscale { return URL(string: "https://tailscale.com/docs/install/mac")! }
        #if arch(arm64)
        let architecture = "aarch64"
        #else
        let architecture = "x86_64"
        #endif
        return URL(string: "https://github.com/rustdesk/rustdesk/releases/download/1.5.3/rustdesk-1.5.3-\(architecture).dmg")!
    }
}

@MainActor
private final class ConnectionModel: ObservableObject {
    @Published var selectedID = ""
    @Published private(set) var peers: [WindowsPC] = []
    @Published private(set) var macAddress: String?
    @Published private(set) var tailscaleURL: URL?
    @Published private(set) var rustDeskURL: URL?
    @Published private(set) var busy = false
    @Published private(set) var networkStatus = "Checking Tailscale…"
    @Published private(set) var connectionStatus = ""

    var canConnect: Bool {
        !busy && rustDeskURL != nil && peers.contains { $0.id == selectedID && $0.online != false }
    }

    func refresh() async {
        guard !busy else { return }
        busy = true
        defer { busy = false }
        await updateNetwork()
    }

    func connect() async {
        guard canConnect else { return }
        let requestedID = selectedID
        connectionStatus = ""
        busy = true
        defer { busy = false }
        await updateNetwork()
        guard let pc = peers.first(where: { $0.id == requestedID && $0.online != false }) else {
            connectionStatus = "The selected PC is unavailable. Check it’s awake and connected to Tailscale."
            return
        }
        guard let rustDeskURL else {
            connectionStatus = "Install RustDesk to start the session."
            return
        }
        do {
            _ = try await NSWorkspace.shared.open([pc.sessionURL], withApplicationAt: rustDeskURL,
                                                  configuration: NSWorkspace.OpenConfiguration())
            UserDefaults.standard.set(pc.id, forKey: "lastWindowsPC")
            connectionStatus = "Opening \(pc.name) in RustDesk. Enter the host’s RustDesk password there."
        } catch {
            connectionStatus = "RustDesk couldn’t open the session. Open RustDesk once, then try again."
        }
    }

    func open(_ supportApp: SupportApp) async {
        connectionStatus = ""
        if let app = supportApp.installedURL {
            do {
                _ = try await NSWorkspace.shared.openApplication(at: app, configuration: NSWorkspace.OpenConfiguration())
            } catch {
                connectionStatus = "Couldn’t open \(supportApp.rawValue). Open it from Applications and try again."
            }
        } else {
            NSWorkspace.shared.open(supportApp.downloadURL)
        }
    }

    private func updateNetwork() async {
        tailscaleURL = SupportApp.tailscale.installedURL
        rustDeskURL = SupportApp.rustDesk.installedURL
        guard let tailscaleURL, let executable = Bundle(url: tailscaleURL)?.executableURL else {
            peers = []
            macAddress = nil
            networkStatus = "Install Tailscale to find the PCs on your network."
            return
        }
        do {
            let snapshot = try await Task.detached(priority: .userInitiated) {
                try Tailnet.read(executable: executable)
            }.value
            macAddress = snapshot.address
            peers = snapshot.windowsPCs
            networkStatus = snapshot.connected && peers.isEmpty
                ? "No Windows PCs found. Check Tailscale on the home PC, then refresh."
                : snapshot.message
            if !peers.contains(where: { $0.id == selectedID }) {
                let previousID = UserDefaults.standard.string(forKey: "lastWindowsPC")
                selectedID = peers.first(where: { $0.id == previousID })?.id
                    ?? (peers.count == 1 ? peers[0].id : "")
            }
        } catch {
            peers = []
            macAddress = nil
            networkStatus = "Tailscale didn’t respond. Open it to check the connection, then refresh."
        }
    }
}

@MainActor
private struct ConnectionView: View {
    @StateObject private var model = ConnectionModel()
    @StateObject private var syncModel = FileSyncModel()

    var body: some View {
        VStack(spacing: 0) {
            VStack(alignment: .leading, spacing: 6) {
                Label("Desk to Desk", systemImage: "display.2")
                    .font(.title2.weight(.semibold))
                    .foregroundStyle(Color(red: 1, green: 0.82, blue: 0.52))
                Text("Remote desktop and file sync").foregroundStyle(.white)
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(20)
            .background(Color(red: 0.14, green: 0.07, blue: 0.22))

            TabView {
                remoteDesktop
                    .tabItem { Label("Remote Desktop", systemImage: "display") }
                FileSyncView(model: syncModel, peers: model.peers,
                             tailscale: model.tailscaleURL.flatMap { Bundle(url: $0)?.executableURL }) {
                    await model.refresh()
                }
                .tabItem { Label("File Sync", systemImage: "folder") }
            }
        }
        .frame(minWidth: 520, idealWidth: 560, minHeight: 540)
        .task {
            await model.refresh()
            while !Task.isCancelled {
                await syncModel.refresh(tailscale: model.tailscaleURL.flatMap { Bundle(url: $0)?.executableURL })
                try? await Task.sleep(for: .seconds(3))
            }
        }
        .onReceive(NotificationCenter.default.publisher(for: NSApplication.didBecomeActiveNotification)) { _ in
            Task { await model.refresh() }
        }
    }

    private var remoteDesktop: some View {
        Form {
            Section("Windows PC") {
                Picker("Connect to", selection: $model.selectedID) {
                    Text(model.peers.isEmpty ? "No Windows PCs found" : "Choose a PC").tag("")
                    ForEach(model.peers) { pc in
                        Text(pc.label).tag(pc.id)
                    }
                }
                .disabled(model.busy || model.peers.isEmpty)
                HStack {
                    Button("Connect") { Task { await model.connect() } }
                        .buttonStyle(.borderedProminent)
                        .keyboardShortcut(.defaultAction)
                        .disabled(!model.canConnect)
                    Button("Refresh devices") { Task { await model.refresh() } }
                        .keyboardShortcut("r")
                        .disabled(model.busy)
                    if model.busy { ProgressView().controlSize(.small) }
                }
                Text(model.networkStatus).foregroundStyle(.secondary)
                if !model.connectionStatus.isEmpty {
                    Text(model.connectionStatus)
                }
            }
            Section("Connection setup") {
                LabeledContent("Tailscale") {
                    Button(model.tailscaleURL == nil ? "Get Tailscale…" : "Open Tailscale") {
                        Task { await model.open(.tailscale) }
                    }
                }
                LabeledContent("RustDesk") {
                    Button(model.rustDeskURL == nil ? "Get RustDesk…" : "Open RustDesk") {
                        Task { await model.open(.rustDesk) }
                    }
                }
                if let address = model.macAddress {
                    LabeledContent("This Mac’s Tailscale address") {
                        Text(address).monospacedDigit().textSelection(.enabled)
                    }
                }
                Text("On the Windows PC, select this Mac in Setup → Configure this PC as host.")
                    .foregroundStyle(.secondary)
                Link("Mac setup instructions", destination: URL(
                    string: "https://heyvian.github.io/dr-fixboi-desk-to-desk/#mac"
                )!)
            }
        }
        .formStyle(.grouped)
    }
}

@main
struct DeskToDeskApp: App {
    var body: some Scene {
        Window("Desk to Desk", id: "remote-desktop") {
            ConnectionView()
        }
        .defaultSize(width: 560, height: 540)
    }
}

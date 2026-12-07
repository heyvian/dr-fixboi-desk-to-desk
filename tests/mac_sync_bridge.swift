import Foundation

@main
struct SyncBridgeTests {
    static func main() async throws {
        let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: root, withIntermediateDirectories: false)
        defer { try? FileManager.default.removeItem(at: root) }
        let tailscale = root.appendingPathComponent("tailscale")
        try "#!/bin/sh\nprintf '%s\\n' '{\"BackendState\":\"Stopped\"}'\n"
            .write(to: tailscale, atomically: true, encoding: .utf8)
        try FileManager.default.setAttributes([.posixPermissions: 0o700], ofItemAtPath: tailscale.path)
        let bridge = SyncBridge(resources: URL(fileURLWithPath: CommandLine.arguments[1]),
                                stateDirectory: root.appendingPathComponent("Settings"))
        let reply = try await bridge.request(["action": "status"], tailscale: tailscale)
        precondition(reply.error == nil && reply.library?.hasSuffix("/Desk to Desk") == true,
                     reply.error ?? "Missing default library.")
        let folder = root.resolvingSymlinksInPath().appendingPathComponent("Working Folder")
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: false)
        let changed = try await bridge.request(["action": "library", "path": folder.path], tailscale: tailscale)
        precondition(changed.error == nil, changed.error ?? "")
        let saved = URL(fileURLWithPath: changed.library ?? "")
        precondition(saved.resolvingSymlinksInPath().path == folder.resolvingSymlinksInPath().path,
                     "Saved \(saved.path) while expecting \(folder.path)")
        await bridge.close()
        print("The Mac client exchanged multiple requests with the packaged sync worker.")
    }
}

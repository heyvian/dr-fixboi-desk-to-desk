import Foundation

@main
struct MacTailnetTests {
    static func main() throws {
        let sample = """
        {
          "BackendState": "Running",
          "TailscaleIPs": ["fd7a:115c:a1e0::25", "100.64.0.25"],
          "Peer": {
            "host-key": {"ID":"host", "HostName":"Tower", "OS":"windows", "Online":true,
                         "TailscaleIPs":["fd7a:115c:a1e0::26", "100.64.0.26"]},
            "other-key": {"ID":"other", "HostName":"Tower", "OS":"Windows", "Online":false,
                          "TailscaleIPs":["100.64.0.27"]},
            "phone-key": {"HostName":"Phone", "OS":"android", "TailscaleIPs":["100.64.0.28"]},
            "outside-key": {"OS":"windows", "TailscaleIPs":["100.128.0.1", "100.64.0.-1", "192.168.0.2"]},
            "invalid-key": {"OS":"windows", "TailscaleIPs":["100.64.0.256", "100.64.0.3?relay=true"]},
            "incomplete-key": {"OS":"windows", "TailscaleIPs":null}
          }
        }
        """
        let decoder = JSONDecoder()
        let tailnet = try decoder.decode(Tailnet.self, from: Data(sample.utf8))
        precondition(tailnet.connected && tailnet.address == "100.64.0.25")
        precondition(tailnet.windowsPCs.map(\.id) == ["host", "other"])
        precondition(tailnet.windowsPCs[0].sessionURL.absoluteString == "rustdesk://connect/100.64.0.26:21118")
        precondition(tailnet.windowsPCs[1].label.contains("Offline"))
        let stopped = try decoder.decode(Tailnet.self, from: Data(sample.replacingOccurrences(
            of: "\"Running\"", with: "\"NeedsLogin\""
        ).utf8))
        precondition(!stopped.connected && stopped.address == nil && stopped.windowsPCs.isEmpty)
        let empty = try decoder.decode(Tailnet.self, from: Data("""
        {"BackendState":"Running","Peer":null,"TailscaleIPs":null}
        """.utf8))
        precondition(empty.connected && empty.address == nil && empty.windowsPCs.isEmpty)

        let directory = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: false)
        defer { try? FileManager.default.removeItem(at: directory) }
        let cli = directory.appendingPathComponent("Tailscale")
        try """
        #!/bin/sh
        [ "$TAILSCALE_BE_CLI" = 1 ] && [ "$1" = status ] && [ "$2" = --json ] || exit 1
        cat <<'EOF'
        \(sample)
        EOF
        """.write(to: cli, atomically: true, encoding: .utf8)
        try FileManager.default.setAttributes([.posixPermissions: 0o700], ofItemAtPath: cli.path)
        let throughCLI = try Tailnet.read(executable: cli)
        precondition(throughCLI.windowsPCs == tailnet.windowsPCs && throughCLI.address == tailnet.address)
        print("Tailscale CLI, Windows PC selection, local address, offline peers, and RustDesk handoff URL passed.")
    }
}

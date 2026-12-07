import Foundation

struct WindowsPC: Identifiable, Equatable, Sendable {
    let id: String
    let name: String
    let address: String
    let online: Bool?

    var label: String {
        online == false ? "\(name) · \(address) · Offline" : "\(name) · \(address)"
    }

    var sessionURL: URL {
        // The address is a validated numeric Tailscale IPv4 address.
        URL(string: "rustdesk://connect/\(address):21118")!
    }
}

struct Tailnet: Decodable, Sendable {
    private struct Device: Decodable, Sendable {
        let ID: String?
        let HostName: String?
        let OS: String?
        let TailscaleIPs: [String]?
        let Online: Bool?
    }

    private let BackendState: String
    private let TailscaleIPs: [String]?
    private let Peer: [String: Device]?

    var connected: Bool { BackendState == "Running" }

    var message: String {
        switch BackendState {
        case "Running": return "Tailscale is connected."
        case "NeedsMachineAuth": return "This Mac is waiting for approval in Tailscale."
        case "Starting": return "Tailscale is starting. Refresh in a moment."
        default: return "Open Tailscale and connect to the same account as the PC."
        }
    }

    var address: String? {
        connected ? TailscaleIPs?.first(where: Self.isIPv4Address) : nil
    }

    var windowsPCs: [WindowsPC] {
        guard connected, let Peer else { return [] }
        return Peer.compactMap { key, device -> WindowsPC? in
            guard device.OS?.caseInsensitiveCompare("windows") == .orderedSame,
                  let address = device.TailscaleIPs?.first(where: Self.isIPv4Address) else { return nil }
            let id = device.ID.flatMap { $0.isEmpty ? nil : $0 } ?? key
            let name = device.HostName.flatMap { $0.isEmpty ? nil : $0 } ?? address
            return WindowsPC(id: id, name: name, address: address, online: device.Online)
        }
        .sorted { $0.label.localizedStandardCompare($1.label) == .orderedAscending }
    }

    private static func isIPv4Address(_ address: String) -> Bool {
        let parts = address.split(separator: ".", omittingEmptySubsequences: false)
        let numbers = parts.compactMap { part -> Int? in
            guard let number = Int(part), (0...255).contains(number), String(number) == part else { return nil }
            return number
        }
        return parts.count == 4 && numbers.count == 4 && numbers[0] == 100 && (64...127).contains(numbers[1])
    }

    static func read(executable: URL) throws -> Tailnet {
        let process = Process()
        process.executableURL = executable
        process.arguments = ["status", "--json"]
        var environment = ProcessInfo.processInfo.environment
        environment["TAILSCALE_BE_CLI"] = "1"
        process.environment = environment
        let output = Pipe()
        process.standardOutput = output
        process.standardError = FileHandle.nullDevice
        process.standardInput = FileHandle.nullDevice
        try process.run()
        let timeout = DispatchWorkItem {
            if process.isRunning { process.terminate() }
        }
        DispatchQueue.global().asyncAfter(deadline: .now() + 8, execute: timeout)
        defer { timeout.cancel() }
        let data = output.fileHandleForReading.readDataToEndOfFile()
        process.waitUntilExit()
        guard process.terminationStatus == 0 else { throw CocoaError(.executableLoad) }
        return try JSONDecoder().decode(Tailnet.self, from: data)
    }
}

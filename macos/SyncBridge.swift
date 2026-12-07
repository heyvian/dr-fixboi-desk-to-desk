import Darwin
import Foundation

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

actor SyncBridge {
    private let resources: URL?
    private let stateDirectory: URL
    private var worker: Process?
    private var requestPipe: Pipe?
    private var replyPipe: Pipe?

    init(resources: URL? = Bundle.main.resourceURL,
         stateDirectory: URL = FileManager.default.homeDirectoryForCurrentUser
            .appendingPathComponent("Library/Application Support/Desk to Desk")) {
        self.resources = resources
        self.stateDirectory = stateDirectory
    }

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
            var buffer = [UInt8](repeating: 0, count: 8192)
            while true {
                let count = buffer.withUnsafeMutableBytes { Darwin.read(output.fileDescriptor, $0.baseAddress, $0.count) }
                if count < 0 && errno == EINTR { continue }
                guard count > 0 else { throw CocoaError(.fileReadUnknown) }
                line.append(contentsOf: buffer.prefix(count))
                if let newline = line.firstIndex(of: 10) {
                    return try JSONDecoder().decode(SyncReply.self, from: Data(line[..<newline]))
                }
            }
        } catch {
            close()
            throw error
        }
    }

    private func start(tailscale: URL) throws {
        close()
        guard let resources else { throw CocoaError(.executableLoad) }
        #if arch(arm64)
        let architecture = "arm64"
        #else
        let architecture = "x86_64"
        #endif
        let process = Process()
        process.executableURL = resources.appendingPathComponent("Python/\(architecture)/python/bin/python3")
        process.arguments = ["-E", "-s", "-B", "-u", resources.appendingPathComponent("Sync/sync_worker.py").path,
                             resources.appendingPathComponent("Sync/syncthing").path, tailscale.path,
                             stateDirectory.path]
        let input = Pipe()
        let output = Pipe()
        _ = fcntl(input.fileHandleForWriting.fileDescriptor, F_SETNOSIGPIPE, 1)
        process.standardInput = input
        process.standardOutput = output
        process.standardError = FileHandle.nullDevice
        try process.run()
        worker = process
        requestPipe = input
        replyPipe = output
    }

    func close() {
        try? requestPipe?.fileHandleForWriting.close()
        try? replyPipe?.fileHandleForReading.close()
        worker?.waitUntilExit()
        worker = nil
        requestPipe = nil
        replyPipe = nil
    }
}

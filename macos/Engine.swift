import Foundation

/// Only the bundled interpreter is used. Messages are UTF-8 JSON, one per line.
/// Neither data nor service credentials appear in the process environment.
final class Engine {
    private let process: Process
    private let input = Pipe()
    private let output = Pipe()
    private let queue = DispatchQueue(label: "GeneDecision.engine")
    private let maxReply = 64 * 1024 * 1024

    static func isPrivateDirectory(_ url: URL) -> Bool {
        guard let attr = try? FileManager.default.attributesOfItem(atPath: url.path),
              (attr[.type] as? FileAttributeType) == .typeDirectory,
              let mode = attr[.posixPermissions] as? NSNumber, mode.intValue & 0o077 == 0,
              let owner = attr[.ownerAccountID] as? NSNumber, owner.uint32Value == getuid() else {
            return false
        }
        return true
    }

    static func configure(_ directory: URL, restoring backup: URL? = nil) throws -> Process {
        guard let resources = Bundle.main.resourceURL else { throw CocoaError(.fileNoSuchFile) }
        let python = resources.appendingPathComponent("Engine/bin/python3.12")
        guard FileManager.default.isExecutableFile(atPath: python.path) else {
            throw CocoaError(.fileNoSuchFile)
        }
        let work = backup == nil ? directory : directory.deletingLastPathComponent()
        if !FileManager.default.fileExists(atPath: work.path) {
            try FileManager.default.createDirectory(at: work, withIntermediateDirectories: false,
                                                    attributes: [.posixPermissions: 0o700])
        }
        guard isPrivateDirectory(work) else {
            throw CocoaError(.fileWriteNoPermission)
        }
        let job = Process()
        job.executableURL = python
        job.currentDirectoryURL = work
        job.environment = ["PATH":"/usr/bin:/bin", "LANG":"en_US.UTF-8", "TMPDIR":work.path, "HOME":work.path]
        job.standardError = FileHandle.nullDevice
        job.arguments = ["-I", "-B", "-m", "genedecision.workbench", "--workspace", directory.path]
                       + (backup.map { ["--restore", $0.path] } ?? ["--stdio"])
        return job
    }

    init(_ directory: URL) throws {
        process = try Engine.configure(directory)
        process.standardInput = input
        process.standardOutput = output
        try process.run()
    }

    func request(_ body: String, _ handler: @escaping (String) -> Void) {
        queue.async { [self] in
            let failure = #"{"ok":false,"error":"DATABASE_UNAVAILABLE"}"#
            func finish(_ response: String) { DispatchQueue.main.async { handler(response) } }
            guard process.isRunning, !body.contains("\n"), !body.contains("\r") else {
                finish(failure)
                return
            }
            guard body.utf8.count <= 48 * 1024 * 1024 else {
                finish(#"{"ok":false,"error":"REQUEST_TOO_LARGE"}"#)
                return
            }
            do {
                try input.fileHandleForWriting.write(contentsOf: Data((body + "\n").utf8))
                var received = Data()
                while received.count <= maxReply {
                    let chunk = output.fileHandleForReading.availableData
                    guard !chunk.isEmpty else { break }
                    received.append(chunk)
                    if received.last == 10 {
                        finish(String(data: received, encoding: .utf8) ?? failure)
                        return
                    }
                }
            } catch { /* No input, output or paths in logs. */ }
            finish(failure)
        }
    }

    func stop() {
        queue.async { [self] in
            try? input.fileHandleForWriting.close()
            if process.isRunning { process.waitUntilExit() }
            try? output.fileHandleForReading.close()
        }
    }
}

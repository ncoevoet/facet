// `swift run core-checks`: exits non-zero on the first failed check.
import Darwin
import FacetCore
import Foundation

var failures = 0
func check(_ condition: Bool, _ name: String) {
    print(condition ? "ok    \(name)" : "FAIL  \(name)")
    if !condition { failures += 1 }
}

let event = ProgressEvent(line: #"@FACET_PROGRESS {"phase": "environment", "current": 50, "total": 200}"#)
check(event?.phase == "environment" && event?.fraction == 0.25, "progress line parses")
check(ProgressEvent(line: #"@FACET_PROGRESS {"phase": "done", "doctor": {"mps_works": true}}"#)?.mpsWorks == true,
      "done line carries the GPU check")
let failure = ProgressEvent(line: #"@FACET_PROGRESS {"phase": "error", "message": "x", "code": "no_space", "params": {"free": "2.1", "needed": "3"}}"#)
check(failure?.code == "no_space" && failure?.params == ["free": "2.1", "needed": "3"], "error line carries its reason")
check(ProgressEvent(line: "Downloading torch (76.9MiB)") == nil && ProgressEvent(line: "@FACET_PROGRESS not json") == nil,
      "other lines are ignored")
check(ProgressEvent(phase: "environment", current: 10, total: 0).fraction == nil, "unknown total has no fraction")
check(InstallLocation.of("/private/var/folders/x4/abc/T/AppTranslocation/1234/d/Facet.app") == .translocated,
      "translocated path is not stable")
check(InstallLocation.of("/Applications/Facet.app") == .stable, "Applications is stable")
// A disk image mounted outside /Volumes is still a disk image.
let imageDir = NSTemporaryDirectory() + "facet-core-checks-\(getpid())"
func hdiutil(_ arguments: [String]) {
    let tool = Process()
    tool.executableURL = URL(fileURLWithPath: "/usr/bin/hdiutil")
    tool.arguments = arguments + ["-quiet"]
    try? tool.run()
    tool.waitUntilExit()
}
hdiutil(["create", "-size", "1m", "-fs", "HFS+", "-volname", "checks", imageDir + ".dmg"])
hdiutil(["attach", "-readonly", "-nobrowse", "-mountpoint", imageDir, imageDir + ".dmg"])
check(InstallLocation.of(imageDir) == .diskImage, "a read-only image outside /Volumes is not stable")
hdiutil(["detach", imageDir])
try? FileManager.default.removeItem(atPath: imageDir + ".dmg")
check(Translations.language(preferred: ["fr-FR", "en"]) == "fr", "preferred language is used")
check(Translations.language(preferred: ["sv-SE"]) == "en", "unsupported language falls back to English")
check(Translations.language(preferred: ["ja-JP"]) == "ja", "a Japanese Mac gets Japanese")
check(Translations.language(preferred: ["ko-KR"]) == "ko", "a Korean Mac gets Korean")
check(Translations.language(preferred: ["kok-IN"]) == "en", "Konkani is not Korean")
let table: [String: Any] = ["macos_app": ["menu": ["open": "Open {name}", "empty": ""]]]
check(Translations.lookup("macos_app.menu.open", in: table) == "Open {name}", "nested lookup")
check(Translations.lookup("macos_app.menu.empty", in: table) == nil, "empty entry counts as missing")
check(Translations.fill("Open {name}", ["name": "Facet"]) == "Open Facet", "placeholders are filled")

check(Supervision.restartsAfterCrash(used: 0, uptime: 10) == 1, "a crash is restarted")
check(Supervision.restartsAfterCrash(used: 3, uptime: 10) == nil, "a crash loop stops after three restarts")
check(Supervision.restartsAfterCrash(used: 3, uptime: 600) == 1, "a long run earns fresh restarts")
check(Supervision.restartsAfterCrash(used: 3, uptime: nil) == nil, "a viewer that never answered earns none")
check(Supervision.isAppPython("/Users/me/.Trash/Facet 2.app/Contents/Resources/python/bin/python3.12"),
      "an old copy in the Trash is still the app")
check(!Supervision.isAppPython("/opt/homebrew/bin/python3.12"), "another Python is not the app")

check(Updates.version(fromTag: "v1.32.0") == "1.32.0" && Updates.version(fromTag: "1.32.0") == "1.32.0", "tag version")
check(Updates.isNewer("1.10.0", than: "1.9.0"), "versions compare as numbers")
check(!Updates.isNewer("1.31", than: "1.31.0") && !Updates.isNewer("1.30.9", than: "1.31.0"), "same or older is no update")
check(Updates.plainNotes("### Fixed\n- **Scan** uses `uv`\n* two") == "Fixed\n• Scan uses uv\n• two", "release notes lose their Markdown")
let sums = "abc123  Facet-1.32.0-1a2b3c4d5.dmg\nDEF456 *other.dmg\n"
check(Updates.checksum(for: "Facet-1.32.0-1a2b3c4d5.dmg", in: sums) == "abc123", "SHA256SUMS text line")
check(Updates.checksum(for: "other.dmg", in: sums) == "def456", "SHA256SUMS binary line, lowercased")
check(Updates.checksum(for: "Facet.dmg", in: sums) == nil, "a file missing from SHA256SUMS has no hash")

let assetURL = URL(string: "https://example.com/Facet.dmg")!
let ok = HTTPURLResponse(url: assetURL, statusCode: 200, httpVersion: nil, headerFields: nil)!
check((try? Updates.requireOK(ok)) != nil, "a complete HTTP download is accepted")
for status in [404, 503, 206] {
    let response = HTTPURLResponse(url: assetURL, statusCode: status, httpVersion: nil, headerFields: nil)!
    do {
        try Updates.requireOK(response)
        check(false, "HTTP \(status) is refused")
    } catch {
        check(error.localizedDescription == "HTTP \(status)", "HTTP \(status) reports its status")
    }
}

enum DetachFailure: Error { case busy, retryFailed }
let mountPath = "/temporary/Facet update/mount"
let normalDetach = ["detach", "-quiet", mountPath]
let forcedDetach = ["detach", "-quiet", "-force", mountPath]
var detachAttempts: [[String]] = []
try await Updates.detachImage(at: mountPath) { detachAttempts.append($0) }
check(detachAttempts == [normalDetach], "normal detach needs no retry")
detachAttempts = []
try await Updates.detachImage(at: mountPath, retryDelay: 0) {
    detachAttempts.append($0)
    if $0 == normalDetach { throw DetachFailure.busy }
}
check(detachAttempts == [normalDetach, forcedDetach], "busy detach is retried on the same mount")
do {
    try await Updates.detachImage(at: mountPath, retryDelay: 0) {
        throw $0 == normalDetach ? DetachFailure.busy : DetachFailure.retryFailed
    }
    check(false, "an image that could not detach is reported")
} catch DetachFailure.retryFailed {
    check(true, "an image that could not detach is reported")
}
detachAttempts = []
do {
    try await Updates.detachImage(at: mountPath, retryDelay: 0) {
        detachAttempts.append($0)
        throw CancellationError()
    }
    check(false, "a cancelled detach is reported")
} catch is CancellationError {
    check(detachAttempts == [normalDetach], "a cancelled detach is not retried")
}

// A port held by a listener must not be offered.
let held = socket(AF_INET, SOCK_STREAM, 0)
var address = sockaddr_in()
address.sin_family = sa_family_t(AF_INET)
address.sin_addr.s_addr = inet_addr("127.0.0.1")
address.sin_port = 0
_ = withUnsafePointer(to: &address) { $0.withMemoryRebound(to: sockaddr.self, capacity: 1) { bind(held, $0, socklen_t(MemoryLayout<sockaddr_in>.size)) } }
var length = socklen_t(MemoryLayout<sockaddr_in>.size)
_ = withUnsafeMutablePointer(to: &address) { $0.withMemoryRebound(to: sockaddr.self, capacity: 1) { getsockname(held, $0, &length) } }
let heldPort = Int(UInt16(bigEndian: address.sin_port))
check(!Ports.isFree(heldPort), "a bound port is not free")
if let offered = Ports.free(preferred: heldPort) {
    check(offered != heldPort, "a held preferred port is skipped")
} else {
    check(false, "a held preferred port is skipped (no free port offered)")
}

// A viewer that just stopped leaves its port in TIME_WAIT; the next viewer can still bind it.
listen(held, 1)
let client = socket(AF_INET, SOCK_STREAM, 0)
_ = withUnsafePointer(to: &address) { $0.withMemoryRebound(to: sockaddr.self, capacity: 1) { connect(client, $0, length) } }
close(accept(held, nil, nil))
close(client)
close(held)
check(Ports.isFree(heldPort), "a port left in TIME_WAIT is free")
check(Ports.free(preferred: heldPort) == heldPort, "a free preferred port is reused")

// A viewer started in a terminal listens on 0.0.0.0; a loopback bind would shadow it.
let wildcard = socket(AF_INET, SOCK_STREAM, 0)
var any = sockaddr_in()
any.sin_family = sa_family_t(AF_INET)
any.sin_addr.s_addr = INADDR_ANY
_ = withUnsafePointer(to: &any) { $0.withMemoryRebound(to: sockaddr.self, capacity: 1) { bind(wildcard, $0, length) } }
listen(wildcard, 1)
_ = withUnsafeMutablePointer(to: &any) { $0.withMemoryRebound(to: sockaddr.self, capacity: 1) { getsockname(wildcard, $0, &length) } }
check(!Ports.isFree(Int(UInt16(bigEndian: any.sin_port))), "a port held on 0.0.0.0 is not free")
close(wildcard)

exit(failures == 0 ? 0 : 1)

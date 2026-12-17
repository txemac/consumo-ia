// Menu bar app: two vertical bars with the plan usage of Claude and Codex; a click opens the detail panel.
//
// The data comes from ai_usage.py (bundled in the app's Resources), which reads the local logs of Claude Code and
// Codex. The panel is panel.html, rendered in a WKWebView inside a popover. Build it with `make app`.

import AppKit
import ServiceManagement
import WebKit

let refreshInterval: TimeInterval = 5 * 60
let panelWidth: CGFloat = 340
let pythonPath = "/opt/homebrew/bin:/Library/Frameworks/Python.framework/Versions/Current/bin:/usr/local/bin:/usr/bin:/bin"

struct Tool {
    let key: String
    let name: String
}

let tools = [
    Tool(key: "claude", name: "Claude"),
    Tool(key: "codex", name: "Codex"),
]

/// Highest used percentage among a tool's limits that have not reset yet, or nil when there is none.
func usedPercent(of summary: [String: Any]?) -> Double? {
    guard let limits = summary?["limits"] as? [[String: Any]] else { return nil }
    let now = Date().timeIntervalSince1970
    let active = limits.compactMap { limit -> Double? in
        if let resetsAt = limit["resets_at"] as? Double, resetsAt < now { return 0 }
        return limit["used_percent"] as? Double
    }
    return active.max()
}

/// Color of a bar by the % used, as in panel.html: blue under 70 %, yellow from 70 % to 90 %, red over 90 %.
func barColor(_ percent: Double) -> NSColor {
    if percent > 90 { return NSColor(red: 1, green: 0.27, blue: 0.23, alpha: 1) }
    if percent >= 70 { return NSColor(red: 0.96, green: 0.77, blue: 0.26, alpha: 1) }
    return NSColor(red: 0.24, green: 0.55, blue: 1, alpha: 1)
}

final class AppDelegate: NSObject, NSApplicationDelegate, NSMenuDelegate {
    private let statusItem = NSStatusBar.system.statusItem(withLength: 24)
    private let popover = NSPopover()
    private let webView = WKWebView(frame: NSRect(x: 0, y: 0, width: panelWidth, height: 420))
    private var data: [String: Any]?
    private var error: String?
    private var panelLoaded = false
    private var timer: Timer?

    func applicationDidFinishLaunching(_ notification: Notification) {
        webView.setValue(false, forKey: "drawsBackground")
        webView.navigationDelegate = self
        if let panel = Bundle.main.url(forResource: "panel", withExtension: "html") {
            webView.loadFileURL(panel, allowingReadAccessTo: panel.deletingLastPathComponent())
        }
        let controller = NSViewController()
        controller.view = webView
        popover.contentViewController = controller
        popover.contentSize = webView.frame.size
        popover.behavior = .transient
        popover.appearance = NSAppearance(named: .darkAqua)

        if let button = statusItem.button {
            button.target = self
            button.action = #selector(statusItemClicked)
            button.sendAction(on: [.leftMouseUp, .rightMouseUp])
        }
        drawIcon()
        refresh()
        timer = Timer.scheduledTimer(withTimeInterval: refreshInterval, repeats: true) { [weak self] _ in
            self?.refresh()
        }
    }

    // MARK: Data

    /// Run ai_usage.py in the background and redraw the icon and the panel with its output.
    @objc func refresh() {
        guard let script = Bundle.main.path(forResource: "ai_usage", ofType: "py") else {
            error = "ai_usage.py is missing from the app bundle."
            return
        }
        if panelLoaded { webView.evaluateJavaScript("setUpdating(true)") }
        DispatchQueue.global(qos: .utility).async {
            let process = Process()
            process.executableURL = URL(fileURLWithPath: "/usr/bin/env")
            process.arguments = ["python3", script]
            process.environment = ["PATH": pythonPath, "HOME": NSHomeDirectory()]
            let output = Pipe()
            let errors = Pipe()
            process.standardOutput = output
            process.standardError = errors
            var parsed: [String: Any]?
            var message: String?
            do {
                try process.run()
                let bytes = output.fileHandleForReading.readDataToEndOfFile()
                let errorBytes = errors.fileHandleForReading.readDataToEndOfFile()
                process.waitUntilExit()
                parsed = try? JSONSerialization.jsonObject(with: bytes) as? [String: Any]
                if parsed == nil {
                    message = String(data: errorBytes, encoding: .utf8) ?? "ai_usage.py printed no data."
                }
            } catch let exception {
                message = "Could not run python3: \(exception.localizedDescription)"
            }
            DispatchQueue.main.async {
                if let parsed { self.data = parsed }
                self.error = message
                self.drawIcon()
                self.updatePanel()
            }
        }
    }

    // MARK: Menu bar icon

    /// Draw the two vertical bars; the image redraws itself when the menu bar switches between light and dark.
    private func drawIcon() {
        let percents = tools.map { usedPercent(of: data?[$0.key] as? [String: Any]) }
        let image = NSImage(size: NSSize(width: 18, height: 18), flipped: false) { _ in
            let barWidth: CGFloat = 6, gap: CGFloat = 3, height: CGFloat = 16, bottom: CGFloat = 1
            for index in tools.indices {
                let x = CGFloat(index) * (barWidth + gap) + 1.5
                let track = NSBezierPath(roundedRect: NSRect(x: x, y: bottom, width: barWidth, height: height),
                                         xRadius: 2, yRadius: 2)
                NSColor.labelColor.withAlphaComponent(0.22).setFill()
                track.fill()
                guard let percent = percents[index] else { continue }
                let filled = max(1.5, height * CGFloat(min(percent, 100)) / 100)
                NSGraphicsContext.saveGraphicsState()
                track.addClip()
                barColor(percent).setFill()
                NSRect(x: x, y: bottom, width: barWidth, height: filled).fill()
                NSGraphicsContext.restoreGraphicsState()
            }
            return true
        }
        statusItem.button?.image = image
        statusItem.button?.toolTip = zip(tools, percents).map { tool, percent in
            "\(tool.name): \(percent.map { "\(Int($0.rounded())) % usado" } ?? "sin datos")"
        }.joined(separator: " · ")
    }

    // MARK: Panel and menu

    @objc private func statusItemClicked() {
        if NSApp.currentEvent?.type == .rightMouseUp {
            showMenu()
        } else if popover.isShown {
            popover.performClose(nil)
        } else if let button = statusItem.button {
            popover.show(relativeTo: button.bounds, of: button, preferredEdge: .minY)
            NSApp.activate(ignoringOtherApps: true)
            refresh()
        }
    }

    /// Send the data (or the error) to panel.html and fit the popover to the rendered height.
    private func updatePanel() {
        guard panelLoaded else { return }
        let script: String
        if let data, let json = try? JSONSerialization.data(withJSONObject: data),
           let text = String(data: json, encoding: .utf8) {
            script = "render(\(text))"
        } else {
            let message = (error ?? "Loading…").replacingOccurrences(of: "\\", with: "\\\\")
                .replacingOccurrences(of: "`", with: "'")
            script = "renderError(`\(message)`)"
        }
        webView.evaluateJavaScript(script) { [weak self] result, _ in
            guard let self, let height = result as? Double else { return }
            self.popover.contentSize = NSSize(width: panelWidth, height: min(CGFloat(height), 700))
        }
    }

    private func showMenu() {
        let menu = NSMenu()
        menu.addItem(withTitle: "Actualizar", action: #selector(refresh), keyEquivalent: "r").target = self
        let login = menu.addItem(withTitle: "Abrir al iniciar sesión", action: #selector(toggleLogin),
                                 keyEquivalent: "")
        login.target = self
        login.state = SMAppService.mainApp.status == .enabled ? .on : .off
        menu.addItem(.separator())
        menu.addItem(withTitle: "Salir", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        statusItem.menu = menu
        statusItem.button?.performClick(nil)
        statusItem.menu = nil
    }

    @objc private func toggleLogin() {
        do {
            if SMAppService.mainApp.status == .enabled {
                try SMAppService.mainApp.unregister()
            } else {
                try SMAppService.mainApp.register()
            }
        } catch let exception {
            let alert = NSAlert()
            alert.messageText = "No se ha podido cambiar el inicio automático"
            alert.informativeText = "\(exception.localizedDescription)\n\nAñádela a mano en Ajustes del Sistema > "
                + "General > Ítems de inicio."
            alert.runModal()
        }
    }
}

extension AppDelegate: WKNavigationDelegate {
    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        panelLoaded = true
        updatePanel()
    }
}

let app = NSApplication.shared
let delegate = AppDelegate()
app.delegate = delegate
app.setActivationPolicy(.accessory)
app.run()

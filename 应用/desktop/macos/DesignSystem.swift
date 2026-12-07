import SwiftUI
import AppKit

enum AppBrand {
    static let name = Bundle.main.object(forInfoDictionaryKey: "CFBundleDisplayName") as? String ?? "Powerful6700"
    static var icon: NSImage? {
        guard let url = Bundle.main.url(forResource: "Powerful6700", withExtension: "png") else { return nil }
        return NSImage(contentsOf: url)
    }
}

// Presentation metadata only. Feature IDs, dependencies and writes belong to the service.
enum UI {
    static let ink = Color(red: 0.12, green: 0.17, blue: 0.17)
    static let accent = Color(red: 0.08, green: 0.37, blue: 0.31)
    static let muted = Color(red: 0.43, green: 0.47, blue: 0.48)
    static let background = Color(red: 0.96, green: 0.97, blue: 0.97)
    static let line = Color.black.opacity(0.07)
    static let amber = Color(red: 0.65, green: 0.36, blue: 0.10)
    // Shared cross-platform checkbox & selectable-row tokens (mirrored in Windows design.py)
    static let checkboxBorder = Color(red: 0.482, green: 0.553, blue: 0.529)        // #7b8d87
    static let checkboxHoverFill = Color(red: 0.957, green: 0.980, blue: 0.969)     // #f4faf7
    static let checkboxDisabledFill = Color(red: 0.945, green: 0.953, blue: 0.949)  // #f1f3f2
    static let checkboxDisabledBorder = Color(red: 0.894, green: 0.910, blue: 0.902)// #e4e8e6
    static let satisfiedBadgeFill = Color(red: 0.918, green: 0.957, blue: 0.941)    // #eaf4f0
    static let satisfiedBadgeCheck = Color(red: 0.420, green: 0.608, blue: 0.549)   // #6b9b8c
    static let rowHoverFill = Color(red: 0.969, green: 0.980, blue: 0.976)          // #f7faf9
    static let rowSelectedFill = Color(red: 0.953, green: 0.976, blue: 0.965)       // #f3f9f6
}

struct BrandCheckboxStyle: ToggleStyle {
    var visualState: String = "selectable"

    func makeBody(configuration: Configuration) -> some View {
        BrandCheckboxControl(configuration: configuration, visualState: visualState)
    }

    private struct BrandCheckboxControl: View {
        let configuration: ToggleStyleConfiguration
        let visualState: String
        @Environment(\.isEnabled) private var enabled
        @State private var hovered = false

        private var isSatisfiedEnabled: Bool {
            !enabled && visualState == "satisfied_enabled"
        }

        private var isInteractive: Bool {
            enabled && visualState == "selectable"
        }

        var body: some View {
            HStack(spacing: 8) {
                ZStack {
                    if isSatisfiedEnabled {
                        RoundedRectangle(cornerRadius: 4.5)
                            .fill(UI.satisfiedBadgeFill)
                            .frame(width: 17, height: 17)
                        Image(systemName: "checkmark")
                            .font(.system(size: 9.5, weight: .bold))
                            .foregroundColor(UI.satisfiedBadgeCheck)
                    } else if !isInteractive {
                        RoundedRectangle(cornerRadius: 4.5)
                            .fill(configuration.isOn ? UI.accent.opacity(0.32) : UI.checkboxDisabledFill)
                            .frame(width: 17, height: 17)
                            .overlay(
                                RoundedRectangle(cornerRadius: 4.5)
                                    .strokeBorder(configuration.isOn ? Color.clear : UI.checkboxDisabledBorder, lineWidth: 1)
                            )
                        if configuration.isOn {
                            Image(systemName: "checkmark")
                                .font(.system(size: 10, weight: .bold))
                                .foregroundColor(.white)
                        }
                    } else if configuration.isOn {
                        RoundedRectangle(cornerRadius: 4.5)
                            .fill(hovered ? UI.accent.opacity(0.88) : UI.accent)
                            .frame(width: 17, height: 17)
                        Image(systemName: "checkmark")
                            .font(.system(size: 10, weight: .bold))
                            .foregroundColor(.white)
                    } else {
                        RoundedRectangle(cornerRadius: 4.5)
                            .fill(hovered ? UI.checkboxHoverFill : Color.white)
                            .frame(width: 17, height: 17)
                            .overlay(
                                RoundedRectangle(cornerRadius: 4.5)
                                    .strokeBorder(hovered ? UI.accent : UI.checkboxBorder, lineWidth: 1.5)
                            )
                    }
                }
                .accessibilityHidden(true)
                configuration.label
            }
            .contentShape(Rectangle())
            .onTapGesture {
                guard isInteractive else { return }
                configuration.isOn.toggle()
            }
            .onHover { inside in
                hovered = inside
                if isInteractive {
                    if inside { NSCursor.pointingHand.push() } else { NSCursor.pop() }
                }
            }
            .onDisappear {
                if hovered && isInteractive { NSCursor.pop() }
                hovered = false
            }
        }
    }
}

struct FeatureListRowContainer<Content: View>: View {
    let selectable: Bool
    let selected: Bool
    let onToggle: () -> Void
    @ViewBuilder let content: Content
    @State private var hovered = false

    var body: some View {
        content
            .background(
                selected ? UI.rowSelectedFill :
                (selectable && hovered ? UI.rowHoverFill : Color.clear)
            )
            .onHover { inside in
                hovered = inside
                if selectable {
                    if inside { NSCursor.pointingHand.push() } else { NSCursor.pop() }
                }
            }
            .onDisappear {
                if hovered && selectable { NSCursor.pop() }
                hovered = false
            }
    }
}

final class HoverTooltipController {
    static let shared = HoverTooltipController()
    private var panel: NSPanel?
    private var labelField: NSTextField?
    private var pendingShow: DispatchWorkItem?
    private weak var activeAnchor: NSView?

    func scheduleShow(text: String, anchor: NSView) {
        cancelPending()
        let clean = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !clean.isEmpty else { hide(); return }
        activeAnchor = anchor
        let delay: TimeInterval = (panel?.isVisible == true) ? 0.03 : 0.12
        let work = DispatchWorkItem { [weak self, weak anchor] in
            guard let self, let anchor, self.activeAnchor === anchor, anchor.window != nil else { return }
            self.showNow(text: clean, anchor: anchor)
        }
        pendingShow = work
        DispatchQueue.main.asyncAfter(deadline: .now() + delay, execute: work)
    }

    func updateTextIfActive(_ text: String, anchor: NSView) {
        guard activeAnchor === anchor, panel?.isVisible == true else { return }
        let clean = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !clean.isEmpty else { hide(for: anchor); return }
        showNow(text: clean, anchor: anchor)
    }

    func hide(for anchor: NSView? = nil) {
        if let anchor, activeAnchor !== anchor { return }
        cancelPending()
        activeAnchor = nil
        panel?.orderOut(nil)
    }

    private func cancelPending() {
        pendingShow?.cancel()
        pendingShow = nil
    }

    private func showNow(text: String, anchor: NSView) {
        guard let hostWindow = anchor.window else { return }
        let (tipPanel, field) = ensurePanel()
        field.stringValue = text
        field.sizeToFit()
        let padX: CGFloat = 9
        let padY: CGFloat = 5
        let tipSize = NSSize(width: ceil(field.frame.width) + padX * 2, height: ceil(field.frame.height) + padY * 2)
        field.frame = NSRect(x: padX, y: padY, width: ceil(field.frame.width), height: ceil(field.frame.height))
        tipPanel.contentView?.frame = NSRect(origin: .zero, size: tipSize)

        let rectInWindow = anchor.convert(anchor.bounds, to: nil)
        let rectOnScreen = hostWindow.convertToScreen(rectInWindow)
        let screenFrame = (hostWindow.screen ?? NSScreen.main)?.visibleFrame ?? NSRect(x: 0, y: 0, width: 1440, height: 900)

        var x = rectOnScreen.midX - tipSize.width / 2
        x = max(screenFrame.minX + 8, min(screenFrame.maxX - tipSize.width - 8, x))
        var y = rectOnScreen.maxY + 6
        if y + tipSize.height > screenFrame.maxY - 6 {
            y = rectOnScreen.minY - tipSize.height - 6
        }
        tipPanel.setFrame(NSRect(x: round(x), y: round(y), width: tipSize.width, height: tipSize.height), display: true)
        if !tipPanel.isVisible {
            tipPanel.orderFrontRegardless()
        }
    }

    private func ensurePanel() -> (NSPanel, NSTextField) {
        if let panel, let labelField { return (panel, labelField) }
        let p = NSPanel(
            contentRect: NSRect(x: 0, y: 0, width: 80, height: 24),
            styleMask: [.borderless, .nonactivatingPanel],
            backing: .buffered,
            defer: false
        )
        p.level = .statusBar
        p.isOpaque = false
        p.backgroundColor = .clear
        p.hasShadow = true
        p.ignoresMouseEvents = true
        p.hidesOnDeactivate = true
        p.collectionBehavior = [.transient, .ignoresCycle]

        let bg = NSView(frame: NSRect(x: 0, y: 0, width: 80, height: 24))
        bg.wantsLayer = true
        bg.layer?.backgroundColor = NSColor(red: 0.12, green: 0.17, blue: 0.17, alpha: 0.94).cgColor
        bg.layer?.cornerRadius = 6
        bg.layer?.masksToBounds = true

        let field = NSTextField(labelWithString: "")
        field.font = NSFont.systemFont(ofSize: 11, weight: .medium)
        field.textColor = .white
        field.lineBreakMode = .byTruncatingTail
        bg.addSubview(field)

        p.contentView = bg
        self.panel = p
        self.labelField = field
        return (p, field)
    }
}

private struct InstantTooltipAnchor: NSViewRepresentable {
    let text: String

    func makeNSView(context: Context) -> TooltipTrackingView {
        let view = TooltipTrackingView()
        view.tooltipText = text
        return view
    }

    func updateNSView(_ nsView: TooltipTrackingView, context: Context) {
        if nsView.tooltipText != text {
            nsView.tooltipText = text
            HoverTooltipController.shared.updateTextIfActive(text, anchor: nsView)
        }
    }

    final class TooltipTrackingView: NSView {
        var tooltipText: String = ""
        private var tracking: NSTrackingArea?

        override func hitTest(_ point: NSPoint) -> NSView? { nil }

        override func updateTrackingAreas() {
            super.updateTrackingAreas()
            if let tracking { removeTrackingArea(tracking) }
            let area = NSTrackingArea(
                rect: bounds,
                options: [.mouseEnteredAndExited, .activeInKeyWindow, .inVisibleRect],
                owner: self,
                userInfo: nil
            )
            addTrackingArea(area)
            tracking = area
        }

        override func mouseEntered(with event: NSEvent) {
            HoverTooltipController.shared.scheduleShow(text: tooltipText, anchor: self)
        }

        override func mouseExited(with event: NSEvent) {
            HoverTooltipController.shared.hide(for: self)
        }

        override func viewWillMove(toWindow newWindow: NSWindow?) {
            if newWindow == nil { HoverTooltipController.shared.hide(for: self) }
            super.viewWillMove(toWindow: newWindow)
        }
    }
}

extension View {
    func instantTooltip(_ text: String) -> some View {
        overlay(InstantTooltipAnchor(text: text).allowsHitTesting(false))
    }
}

struct PrimaryStyle: ButtonStyle {
    var secondary = false
    var destructive = false
    @Environment(\.isEnabled) private var enabled
    func makeBody(configuration: Configuration) -> some View {
        configuration.label.font(.system(size: 13, weight: .semibold))
            .padding(.horizontal, 18).padding(.vertical, 11)
            .foregroundColor(secondary ? UI.ink : .white)
            .background(secondary ? Color.black.opacity(configuration.isPressed ? 0.09 : 0.045)
                        : (destructive ? Color(red: 0.68, green: 0.22, blue: 0.20) : UI.accent)
                            .opacity(configuration.isPressed ? 0.8 : 1))
            .clipShape(RoundedRectangle(cornerRadius: 8))
            .opacity(enabled ? 1 : 0.38)
    }
}
struct Panel<Content: View>: View {
    @ViewBuilder let content: Content
    var body: some View {
        VStack(alignment: .leading, spacing: 0) { content }
            .foregroundColor(UI.ink)
            .padding(20).frame(maxWidth: .infinity, alignment: .leading)
            .background(.white).clipShape(RoundedRectangle(cornerRadius: 12))
            .overlay(RoundedRectangle(cornerRadius: 12).stroke(UI.line))
    }
}
struct PageTitle: View {
    let title: String
    let subtitle: String
    var body: some View {
        VStack(alignment: .leading, spacing: 7) {
            Text(title).font(.system(size: 23, weight: .bold))
            Text(subtitle).font(.system(size: 12)).foregroundColor(UI.muted)
                .fixedSize(horizontal: false, vertical: true)
        }
    }
}
struct StatusPill: View {
    let text: String
    var good = true
    var body: some View {
        Label(text, systemImage: good ? "checkmark.circle.fill" : "circle.lefthalf.filled")
            .font(.system(size: 11, weight: .medium))
            .foregroundColor(good ? UI.accent : UI.amber)
            .padding(.horizontal, 10).padding(.vertical, 6)
            .background((good ? UI.accent : UI.amber).opacity(0.07))
            .clipShape(Capsule())
    }
}
extension FeatureRow {
    var title: String {
        switch id {
        case "ftp": return "FTP 传输"
        case "shutter": return "关机快门帘"
        case "exposure": return "灵活曝光"
        case "sound": return "电子快门声音"
        case "pixel_shift": return "位移多帧合成"
        case "dynamic_active": return "动态增强防抖"
        default: return name
        }
    }
    var explanation: String {
        switch id {
        case "ftp": return "解锁原生 FTP 菜单与传输设置，支持自定义键发起 FTP 上传"
        case "native_english": return "在相机语言菜单中增加 English，保留简体中文；关闭前先切回中文"
        case "shutter": return "关机闭帘与静音模式联动"
        case "exposure": return "视频快门、光圈、ISO 独立控制"
        case "sound": return "解锁电子快门声音与音量选项"
        case "pixel_shift": return "解锁 Pixel Shift 菜单，成像效果待完整验证"
        case "dynamic_active": return "新增录像防抖「动态增强」，保留原有拍摄条件限制"
        case "fl23": return "新增独立 FL2／FL3、图标及完整说明；可与其他功能一起选择，保留简称"
        case "creative_look_names": return "主列表和编号 1～6 显示完整名称，可独立启用"
        case "custom_shutter_sound": return "十槽固定编号自定义快门声（含“默认”与槽位 1～10）；解锁自动启用「电子快门声音」，可单独关闭"
        case "cine_ei": return "解锁视频 Cine EI／Cine EI快速、Base ISO 800/2500 双档满锁与「Base ISO切换」自定义键，开机自动挂载"
        default: return "按当前适配管理此功能"
        }
    }
    var icon: String {
        switch id {
        case "ftp": return "arrow.up.arrow.down"
        case "shutter": return "camera.aperture"
        case "exposure": return "slider.horizontal.3"
        case "sound": return "speaker.wave.2"
        case "native_english": return "globe"
        case "dynamic_active": return "viewfinder"
        case "fl23": return "camera.filters"
        case "creative_look_names": return "character.bubble"
        case "custom_shutter_sound": return "waveform.path.ecg"
        case "cine_ei": return "film"
        default: return "square.3.layers.3d"
        }
    }
    var stateText: String { update_available == true ? (state == "partial" ? "待重装" : "已解锁 · 可更新") : state == "unknown" ? "尚未读取" : state == "enabled" ? "已解锁" : state == "disabled" ? "未解锁" : "部分解锁" }
}
extension BackupRow {
    var dateText: String {
        let formatter = ISO8601DateFormatter()
        formatter.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
        let date = formatter.date(from: created_at) ?? ISO8601DateFormatter().date(from: created_at)
        guard let date = date else { return created_at }
        let output = DateFormatter(); output.dateFormat = "MM月dd日 HH:mm"
        return output.string(from: date)
    }
}

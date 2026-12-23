import SwiftUI

struct ShutterSoundMarketView: View {
    @ObservedObject var session: AudioMarketSession
    @ObservedObject var model: PreviewModel
    let physical: Bool
    let onConnect: () -> Void
    let onGoToFeatures: () -> Void
    let onInstall: (MarketSound) -> Void

    @State private var renamingSound: MarketSound?
    @State private var deletingSound: MarketSound?
    @State private var withdrawingSound: MarketSound?
    @State private var showUploadSheet = false
    @State private var uploadPreselectedID: String?
    @State private var renameText = ""
    @State private var renameError = ""

    private var sounds: [MarketSound] {
        let personalIDs = Set(session.personalSounds.map { $0.id.lowercased() })
        let communityIDs = Set(session.communitySounds.map { $0.id.lowercased() })
        let base = session.personalSounds + session.communitySounds + session.catalogSounds + session.demoSounds.filter {
            let key = $0.id.lowercased()
            return !personalIDs.contains(key) && !communityIDs.contains(key)
        }
        return base
    }

    private var filteredSounds: [MarketSound] {
        let text = session.query.trimmingCharacters(in: .whitespacesAndNewlines)
        let matched = sounds.filter { sound in
            let included = session.category == "全部声音" ||
                (session.category == "社区分享" && (sound.isCommunity || sound.isBuiltIn)) ||
                (session.category == "收藏" && session.favorites.contains(sound.id)) ||
                (session.category == "我的音频" && sound.personal)
            return included && (text.isEmpty ||
                ([sound.title, sound.subtitle, sound.author] + sound.tags)
                    .contains { $0.localizedStandardContains(text) })
        }
        if session.category == "全部声音" {
            return matched.sorted { lhs, rhs in
                if lhs.personal != rhs.personal { return lhs.personal }
                return compareBySortOrder(lhs, rhs)
            }
        }
        if session.category == "社区分享" {
            return matched.sorted(by: compareBySortOrder)
        }
        return matched
    }

    private func compareBySortOrder(_ lhs: MarketSound, _ rhs: MarketSound) -> Bool {
        let lc = session.counts(for: lhs)
        let rc = session.counts(for: rhs)
        switch session.sortOrder {
        case "favorites":
            let lf = lc?.favorites ?? -1, rf = rc?.favorites ?? -1
            if lf != rf { return lf > rf }
            return (lc?.installs ?? -1) > (rc?.installs ?? -1)
        case "recent":
            return false
        default:
            let li = lc?.installs ?? -1, ri = rc?.installs ?? -1
            if li != ri { return li > ri }
            return (lc?.favorites ?? -1) > (rc?.favorites ?? -1)
        }
    }

    private var connected: Bool { model.isCameraConnected }
    private var soundUnlocked: Bool { model.electronicSoundUnlocked }
    private var customUnlocked: Bool { model.customSoundUnlocked }
    private var canInstall: Bool { model.canInstallAudioOnCamera && !model.isBusy }

    private var installDisabledReason: String {
        if model.isBusy { return "请等待当前相机操作完成" }
        if !connected { return "请先连接相机并完成状态检查" }
        if !soundUnlocked { return "需先在「功能管理」解锁「电子快门声音」" }
        if !customUnlocked { return "当前相机未安装十槽自定义快门声固件" }
        return "选择目标槽位并写入相机"
    }

    private struct MarketToolbarButtonStyle: ButtonStyle {
        enum Kind { case primary, secondary, subtle }
        var kind: Kind
        var height: CGFloat = 34
        var horizontalPadding: CGFloat = 14
        var fontSize: CGFloat = 12.5
        var cornerRadius: CGFloat = 8
        @Environment(\.isEnabled) private var enabled

        func makeBody(configuration: Configuration) -> some View {
            let fg: Color = {
                switch kind {
                case .primary: return .white
                case .secondary: return UI.accent
                case .subtle: return UI.ink
                }
            }()
            let bg: Color = {
                switch kind {
                case .primary:
                    return UI.accent.opacity(configuration.isPressed ? 0.84 : 1)
                case .secondary:
                    return configuration.isPressed ? UI.accent.opacity(0.11) : .white
                case .subtle:
                    return configuration.isPressed ? Color.black.opacity(0.05) : .white
                }
            }()
            let stroke: Color = {
                switch kind {
                case .primary: return .clear
                case .secondary: return UI.accent.opacity(0.28)
                case .subtle: return UI.line
                }
            }()
            configuration.label
                .font(.system(size: fontSize, weight: kind == .subtle ? .medium : .semibold))
                .foregroundColor(fg)
                .padding(.horizontal, horizontalPadding)
                .frame(height: height)
                .background(bg, in: RoundedRectangle(cornerRadius: cornerRadius))
                .overlay(RoundedRectangle(cornerRadius: cornerRadius).strokeBorder(stroke, lineWidth: 1))
                .opacity(enabled ? 1 : 0.42)
                .contentShape(RoundedRectangle(cornerRadius: cornerRadius))
        }
    }

    var body: some View {
        VStack(spacing: 0) {
            cameraStatusPanel
            Divider()

            HStack(spacing: 10) {
                Text("快门声市场").font(.system(size: 22, weight: .bold))
                Spacer(minLength: 16)
                searchField.frame(maxWidth: 300)
                Button {
                    uploadPreselectedID = session.personalSounds.first?.id
                    showUploadSheet = true
                } label: {
                    Label("上传分享", systemImage: "arrow.up.circle")
                }
                .buttonStyle(MarketToolbarButtonStyle(kind: .secondary, height: 34, horizontalPadding: 14, fontSize: 12.5, cornerRadius: 8))
                .help("将本地裁剪好的快门声上传分享到社区市场")
                Button { session.upload() } label: {
                    Label("导入音频", systemImage: "square.and.arrow.down")
                }
                .buttonStyle(MarketToolbarButtonStyle(kind: .primary, height: 34, horizontalPadding: 15, fontSize: 12.5, cornerRadius: 8))
                .help("支持 MP3、M4A、AAC、WAV、AIFF、FLAC 和 CAF，导入时可试听并裁剪 10 毫秒～2 秒片段。")
            }.padding(.horizontal, 28).padding(.top, 18).padding(.bottom, 8)

            categoryBar
            if !session.communityNotice.isEmpty {
                HStack(spacing: 6) {
                    Image(systemName: "wifi.slash").accessibilityHidden(true)
                    Text(session.communityNotice)
                }
                .font(.system(size: 11)).foregroundColor(UI.muted)
                .frame(maxWidth: .infinity, alignment: .leading)
                .padding(.horizontal, 28).padding(.bottom, 4)
            }

            ScrollView {
                if session.loadingCatalog && filteredSounds.isEmpty {
                    ProgressView("正在加载声音…").frame(maxWidth: .infinity).padding(50)
                } else if filteredSounds.isEmpty {
                    emptyState
                } else {
                    LazyVGrid(columns: [GridItem(.adaptive(minimum: 292), spacing: 10)], spacing: 10) {
                        ForEach(filteredSounds) { sound in soundCard(sound) }
                    }.padding(.horizontal, 28).padding(.vertical, 6).padding(.bottom, 12)
                }
            }

            if !session.error.isEmpty {
                Label(session.error, systemImage: "exclamationmark.circle")
                    .font(.system(size: 12)).foregroundColor(UI.amber)
                    .frame(maxWidth: .infinity, alignment: .leading).padding(.horizontal, 28).padding(.vertical, 10)
            } else if !session.message.isEmpty {
                Label(session.message, systemImage: "checkmark.circle.fill")
                    .font(.system(size: 12)).foregroundColor(UI.accent)
                    .frame(maxWidth: .infinity, alignment: .leading).padding(.horizontal, 28).padding(.vertical, 10)
            }
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .background(UI.background).foregroundColor(UI.ink)
        .task { await session.loadCatalog() }
        .onDisappear { session.stopPreview() }
        .sheet(item: $renamingSound) { sound in
            audioRenameSheet(for: sound)
        }
        .sheet(isPresented: $showUploadSheet) {
            CommunityUploadSheet(session: session, initialSoundID: uploadPreselectedID) {
                showUploadSheet = false
            }
        }
        .sheet(item: $session.trimRequest) { request in
            AudioTrimSheet(session: session, request: request)
        }
        .alert("从社区市场撤回？", isPresented: Binding(
            get: { withdrawingSound != nil },
            set: { if !$0 { withdrawingSound = nil } }
        ), presenting: withdrawingSound) { sound in
            Button("确认撤回", role: .destructive) {
                Task {
                    do { try await session.deleteCommunitySound(sound) }
                    catch { session.error = error.localizedDescription }
                }
            }
            Button("取消", role: .cancel) {}
        } message: { sound in
            Text("「\(sound.title)」将从社区快门声市场下架并删除云端音频，本地「我的音频」不受影响。")
        }
        .alert("删除本地音频？", isPresented: Binding(
            get: { deletingSound != nil },
            set: { if !$0 { deletingSound = nil } }
        ), presenting: deletingSound) { sound in
            Button("移到废纸篓", role: .destructive) {
                do { try session.trashPersonalSound(sound) }
                catch { session.error = error.localizedDescription }
            }
            Button("取消", role: .cancel) {}
        } message: { sound in
            Text("「\(sound.title)」将从「我的音频」移到废纸篓。")
        }
    }

    private var sortOrderTitle: String {
        switch session.sortOrder {
        case "favorites": return "收藏最多"
        case "recent": return "最新发布"
        default: return "安装最多"
        }
    }

    private var categoryBar: some View {
        HStack(spacing: 8) {
            ForEach(["全部声音", "社区分享", "收藏", "我的音频"], id: \.self) { item in
                let selected = session.category == item
                Button { session.category = item } label: {
                    Text(item)
                        .font(.system(size: 12, weight: selected ? .semibold : .regular))
                        .padding(.horizontal, 13)
                        .frame(height: 30)
                        .foregroundColor(selected ? UI.accent : UI.muted)
                        .background(selected ? UI.accent.opacity(0.09) : Color.clear, in: RoundedRectangle(cornerRadius: 7))
                }.buttonStyle(.plain)
            }
            Spacer()
            if session.category == "全部声音" || session.category == "社区分享" {
                Menu {
                    Button("安装最多") { session.sortOrder = "popular" }
                    Button("收藏最多") { session.sortOrder = "favorites" }
                    Button("最新发布") { session.sortOrder = "recent" }
                } label: {
                    HStack(spacing: 6) {
                        Text(sortOrderTitle)
                            .font(.system(size: 11.5, weight: .medium))
                            .foregroundColor(UI.ink)
                        Image(systemName: "chevron.up.chevron.down")
                            .font(.system(size: 9, weight: .semibold))
                            .foregroundColor(UI.muted)
                    }
                    .padding(.horizontal, 10)
                    .frame(height: 28)
                    .background(.white, in: RoundedRectangle(cornerRadius: 7))
                    .overlay(RoundedRectangle(cornerRadius: 7).strokeBorder(UI.line, lineWidth: 1))
                }
                .menuStyle(.borderlessButton)
                .menuIndicator(.hidden)
                .fixedSize()
                .accessibilityLabel("排序方式：" + sortOrderTitle)
                .onChange(of: session.sortOrder) { _ in
                    Task { await session.loadCatalog(refresh: true) }
                }
            }
            Text("\(filteredSounds.count) 个声音").font(.system(size: 11)).foregroundColor(UI.muted)
            Button { Task { await session.loadCatalog(refresh: true) } } label: {
                Label("刷新目录", systemImage: "arrow.clockwise")
            }
            .buttonStyle(MarketToolbarButtonStyle(kind: .subtle, height: 28, horizontalPadding: 10, fontSize: 11.5, cornerRadius: 7))
            .disabled(session.loadingCatalog)
        }.padding(.horizontal, 28).padding(.vertical, 6)
    }

    private func audioRenameSheet(for sound: MarketSound) -> some View {
        let trimmedRename = renameText.trimmingCharacters(in: .whitespacesAndNewlines)
        let validationError = AudioMarketSession.cameraSlotNameError(trimmedRename)
        return VStack(alignment: .leading, spacing: 14) {
            Text("重命名音频").font(.system(size: 18, weight: .bold))
            Text("修改「我的音频」中的显示名称；写入相机时将直接使用该名称（支持中文与英文，无需 .wav 后缀）。")
                .font(.system(size: 12)).foregroundColor(UI.muted)
            TextField("输入音频名称（支持中文、英文、数字、空格及 ._-）", text: $renameText)
                .textFieldStyle(.roundedBorder)
            if let validationError, !trimmedRename.isEmpty {
                Label(validationError, systemImage: "exclamationmark.triangle.fill")
                    .font(.system(size: 11)).foregroundColor(UI.amber)
            } else {
                Text("写入相机槽位名称：\(trimmedRename.isEmpty ? "（未输入）" : trimmedRename)")
                    .font(.system(size: 11)).foregroundColor(UI.accent)
            }
            if !renameError.isEmpty {
                Label(renameError, systemImage: "exclamationmark.triangle.fill")
                    .font(.system(size: 11)).foregroundColor(UI.amber)
            }
            HStack {
                Button("取消") { renamingSound = nil }.keyboardShortcut(.cancelAction)
                Spacer()
                Button("保存") {
                    do {
                        _ = try session.renamePersonalSound(sound, to: renameText)
                        renameError = ""
                        renamingSound = nil
                    } catch {
                        renameError = error.localizedDescription
                    }
                }
                .buttonStyle(PrimaryStyle())
                .disabled(trimmedRename.isEmpty || validationError != nil)
            }
        }
        .padding(22)
        .frame(width: 440)
        .foregroundColor(UI.ink)
    }

    private var cameraStatusPanel: some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack(spacing: 10) {
                statusBadge(
                    icon: connected ? "checkmark.circle.fill" : "cable.connector",
                    text: connected ? "连接状态：已连接" : "连接状态：未连接",
                    tint: connected ? UI.accent : UI.muted
                )
                if connected {
                    statusBadge(
                        icon: soundUnlocked ? "speaker.wave.2.fill" : "speaker.slash",
                        text: "电子快门声音：" + featureLabel(model.electronicSoundState),
                        tint: soundUnlocked ? UI.accent : UI.amber
                    )
                    statusBadge(
                        icon: customUnlocked ? (model.customSoundUpdateAvailable ? "arrow.up.circle.fill" : "waveform.circle.fill") : "waveform",
                        text: "自定义快门声：" + (customUnlocked && model.customSoundUpdateAvailable ? "可升级 2 秒" : customLabel(model.customSoundState)),
                        tint: customUnlocked ? (model.customSoundUpdateAvailable ? UI.amber : UI.accent) : (model.customSoundState == "disabled" ? UI.muted : UI.amber)
                    )
                } else {
                    Text("功能状态：连接后检查 · 未连接时仅支持试听、收藏和本地音频导入")
                        .font(.system(size: 11.5)).foregroundColor(UI.muted)
                        .lineLimit(1)
                }
                Spacer(minLength: 10)
                if physical && connected {
                    CameraDisconnectControl(model: model, toolbarHeight: 30)
                }
                if !connected {
                    Button(physical ? "连接相机" : "演示连接", action: onConnect)
                        .buttonStyle(MarketToolbarButtonStyle(kind: .primary, height: 30, horizontalPadding: 14, fontSize: 12, cornerRadius: 7))
                        .disabled(model.cameraOperationActive)
                } else if !soundUnlocked || !customUnlocked {
                    if soundUnlocked && model.customSoundRecoverable {
                        Button("无损恢复（保留音频）") {
                            model.send("recover_custom_sound")
                        }
                        .buttonStyle(MarketToolbarButtonStyle(kind: .primary, height: 30, horizontalPadding: 14, fontSize: 12, cornerRadius: 7))
                        .disabled(model.isBusy)
                        Button("去功能管理", action: onGoToFeatures)
                            .buttonStyle(MarketToolbarButtonStyle(kind: .secondary, height: 30, horizontalPadding: 12, fontSize: 12, cornerRadius: 7))
                            .disabled(model.isBusy)
                    } else {
                        Button("去功能管理", action: onGoToFeatures)
                            .buttonStyle(MarketToolbarButtonStyle(kind: .primary, height: 30, horizontalPadding: 14, fontSize: 12, cornerRadius: 7))
                            .disabled(model.isBusy)
                    }
                } else if model.customSoundUpdateAvailable {
                    Button("升级至 2 秒固件", action: onGoToFeatures)
                        .buttonStyle(MarketToolbarButtonStyle(kind: .primary, height: 30, horizontalPadding: 14, fontSize: 12, cornerRadius: 7))
                        .disabled(model.isBusy)
                } else {
                    Button("功能管理", action: onGoToFeatures)
                        .buttonStyle(MarketToolbarButtonStyle(kind: .secondary, height: 30, horizontalPadding: 12, fontSize: 12, cornerRadius: 7))
                        .disabled(model.isBusy)
                }
            }

            if physical && !connected && model.state?.camera_disconnect != nil {
                CameraDisconnectControl(model: model, showsAction: false)
            }

            if connected && soundUnlocked && customUnlocked && model.customSoundUpdateAvailable {
                Label(
                    model.customSoundInPlaceUpdate
                        ? "当前相机为旧版自定义快门声固件（最长 350 毫秒）；点击「升级至 2 秒固件」前往「功能管理」点「更新 自定义快门声」，可原位无损升级（完整保留全部 10 槽音频）。"
                        : "当前相机为较早版本的自定义快门声固件（最长 350 毫秒）；前往「功能管理」可升级至最新 2 秒变长版本。",
                    systemImage: "arrow.up.circle"
                )
                .font(.system(size: 11)).foregroundColor(UI.amber)
                .fixedSize(horizontal: false, vertical: true)
            }

            if connected && (!soundUnlocked || !customUnlocked) {
                let reason: String = {
                    if !soundUnlocked {
                        return "当前相机尚未解锁「电子快门声音」；请先在「功能管理」解锁电子快门声音。"
                    }
                    return model.state?.custom_sound?.reason ?? "当前相机未检测到十槽自定义快门声固件，暂不可写入声音槽位。"
                }()
                HStack(alignment: .firstTextBaseline, spacing: 5) {
                    Image(systemName: "info.circle").accessibilityHidden(true)
                    Text(reason).textSelection(.enabled)
                }
                .font(.system(size: 11))
                .foregroundColor(UI.amber)
                .fixedSize(horizontal: false, vertical: true)
            }
        }
        .padding(.horizontal, 28)
        .padding(.vertical, 10)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(.white)
    }

    private func statusBadge(icon: String, text: String, tint: Color) -> some View {
        Label(text, systemImage: icon)
            .font(.system(size: 11, weight: .medium))
            .foregroundColor(tint)
            .padding(.horizontal, 9).padding(.vertical, 4)
            .background(tint.opacity(0.08), in: Capsule())
    }

    private func featureLabel(_ state: String) -> String {
        switch state {
        case "enabled": return "已解锁"
        case "disabled": return "未解锁"
        case "partial": return "部分解锁"
        default: return "未读取"
        }
    }

    private func customLabel(_ state: String) -> String {
        switch state {
        case "enabled": return "已解锁"
        case "disabled": return "未安装"
        case "partial": return "部分改动"
        case "error": return "校验失败"
        default: return "未读取"
        }
    }

    private var searchField: some View {
        HStack(spacing: 8) {
            Image(systemName: "magnifyingglass").font(.system(size: 12)).foregroundColor(UI.muted).accessibilityHidden(true)
            TextField("搜索声音名称或关键词", text: $session.query).textFieldStyle(.plain)
                .accessibilityLabel("搜索音频市场")
            if !session.query.isEmpty {
                Button { session.query = "" } label: { Image(systemName: "xmark.circle.fill") }
                    .buttonStyle(.plain).foregroundColor(UI.muted).accessibilityLabel("清空搜索")
            }
        }.font(.system(size: 12.5)).padding(.horizontal, 11).frame(height: 34)
            .background(.white, in: RoundedRectangle(cornerRadius: 8))
            .overlay(RoundedRectangle(cornerRadius: 8).strokeBorder(UI.line, lineWidth: 1))
    }

    private var emptyState: some View {
        let queryEmpty = session.query.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
        let icon: String = !queryEmpty ? "magnifyingglass" : (session.category == "收藏" ? "bookmark" : "waveform")
        let title: String = !queryEmpty ? "没有找到匹配的声音" :
            session.category == "收藏" ? "还没有收藏" :
            session.category == "我的音频" ? "还没有本地音频" : "这里还没有音频"
        let desc: String = !queryEmpty ? "试试其他名称或作者关键词，也可以清空搜索查看全部声音。" :
            session.category == "收藏" ? "点击声音卡片右上角的收藏按钮，即可将喜欢的快门声收藏到这里。" :
            session.category == "我的音频" ? "点击右上角「导入音频」导入 MP3、M4A、WAV 等音频，支持试听并裁剪 10 毫秒～2 秒片段。" :
            "支持导入 MP3、M4A、WAV 等 2 秒以内音频，或到「全部声音」中试听。"
        return VStack(spacing: 12) {
            Image(systemName: icon)
                .font(.system(size: 30)).foregroundColor(UI.muted)
            Text(title)
                .font(.system(size: 16, weight: .semibold))
            Text(desc)
                .font(.system(size: 12)).foregroundColor(UI.muted)
                .multilineTextAlignment(.center)
                .frame(maxWidth: 460)
        }.frame(maxWidth: .infinity).padding(.vertical, 62)
    }

    private func soundCard(_ sound: MarketSound) -> some View {
        let active = session.playingID == sound.id || session.preparingID == sound.id
        let favorite = session.favorites.contains(sound.id)
        let selected = session.selectedSoundID == sound.id
        let sharedMatch = (sound.personal && !sound.isOfficial) ? session.duplicateCommunitySound(for: sound) : nil
        let summary = sound.subtitle.isEmpty ? sound.tags.joined(separator: " · ") : sound.subtitle
        let sourceLabel: String = {
            if sound.isCommunity || sound.isOfficial { return sound.author }
            if sound.personal { return sharedMatch != nil ? "社区同步" : "仅本机" }
            return sound.author
        }()
        return VStack(alignment: .leading, spacing: 0) {
            // Zone 1: Main Body (Play | Title + Badge + Subtitle | Large Favorite + Large Install)
            HStack(spacing: 10) {
                Button { session.preview(sound) } label: {
                    Image(systemName: active ? "stop.fill" : "play.fill")
                        .font(.system(size: 13, weight: .semibold))
                        .frame(width: 36, height: 36)
                        .foregroundColor(active ? .white : UI.accent)
                        .background(active ? UI.accent : UI.accent.opacity(0.09),
                                    in: RoundedRectangle(cornerRadius: 9))
                        .contentShape(Rectangle())
                }.buttonStyle(.borderless)
                    .instantTooltip(active ? "停止试听" : "试听")
                    .accessibilityLabel((active ? "停止试听：" : "试听：") + sound.title)

                VStack(alignment: .leading, spacing: 3) {
                    HStack(spacing: 5) {
                        Text(sound.title)
                            .font(.system(size: 13.5, weight: .semibold))
                            .lineLimit(1)
                            .help(sound.title)
                        if sound.isOfficial {
                            Text("官方")
                                .font(.system(size: 9.5, weight: .semibold))
                                .foregroundColor(UI.accent)
                                .padding(.horizontal, 5.5).padding(.vertical, 1.5)
                                .background(UI.accent.opacity(0.12), in: Capsule())
                                .fixedSize()
                        } else if sound.isCommunity && sound.owned && !sound.isOfficial {
                            Text("我上传的")
                                .font(.system(size: 9.5, weight: .medium))
                                .foregroundColor(UI.accent)
                                .padding(.horizontal, 5.5).padding(.vertical, 1.5)
                                .background(UI.accent.opacity(0.1), in: Capsule())
                                .fixedSize()
                        } else if sharedMatch != nil {
                            Text("已分享")
                                .font(.system(size: 9.5, weight: .medium))
                                .foregroundColor(UI.accent)
                                .padding(.horizontal, 5.5).padding(.vertical, 1.5)
                                .background(UI.accent.opacity(0.1), in: Capsule())
                                .fixedSize()
                        }
                    }
                    Text(summary)
                        .font(.system(size: 11))
                        .foregroundColor(UI.muted)
                        .lineLimit(1)
                        .help(summary)
                }.frame(maxWidth: .infinity, alignment: .leading)

                HStack(spacing: 6) {
                    Button { session.toggleFavorite(sound) } label: {
                        Image(systemName: favorite ? "bookmark.fill" : "bookmark")
                            .font(.system(size: 14, weight: .semibold))
                            .foregroundColor(favorite ? UI.accent : UI.muted)
                            .frame(width: 32, height: 32)
                            .background(favorite ? UI.accent.opacity(0.12) : Color.black.opacity(0.038),
                                        in: RoundedRectangle(cornerRadius: 8))
                            .contentShape(Rectangle())
                    }.buttonStyle(.borderless)
                        .instantTooltip(favorite ? "取消收藏" : "收藏")
                        .accessibilityLabel((favorite ? "取消收藏：" : "收藏：") + sound.title)

                    Button { onInstall(sound) } label: {
                        HStack(spacing: 4) {
                            Image(systemName: "arrow.down.to.line")
                                .font(.system(size: 11.5, weight: .semibold))
                            Text("安装")
                                .font(.system(size: 12, weight: .semibold))
                        }
                        .foregroundColor(canInstall ? UI.accent : UI.muted.opacity(0.65))
                        .padding(.horizontal, 10)
                        .frame(height: 32)
                        .background(canInstall ? UI.accent.opacity(0.09) : Color.black.opacity(0.038),
                                    in: RoundedRectangle(cornerRadius: 8))
                        .overlay(
                            RoundedRectangle(cornerRadius: 8)
                                .strokeBorder(canInstall ? UI.accent.opacity(0.22) : Color.black.opacity(0.06), lineWidth: 1)
                        )
                        .contentShape(RoundedRectangle(cornerRadius: 8))
                    }.buttonStyle(.plain)
                        .fixedSize()
                        .disabled(!canInstall)
                        .instantTooltip(installDisabledReason)
                        .accessibilityLabel("安装到相机：" + sound.title)
                }
            }
            .padding(.horizontal, 12)
            .padding(.vertical, 11)

            // Hairline Divider
            Rectangle()
                .fill(Color.black.opacity(0.055))
                .frame(height: 1)

            // Zone 2: Footer Strip (Duration + Source + Stats | Compact Secondary Management Icons)
            HStack(spacing: 8) {
                HStack(spacing: 7) {
                    Text("\(sound.durationMS) 毫秒")
                        .font(.system(size: 11).monospacedDigit())
                        .fixedSize()
                    if !sourceLabel.isEmpty {
                        Text(sourceLabel)
                            .font(.system(size: 11))
                            .lineLimit(1)
                            .help(sourceLabel)
                    }
                    if let stats = session.counts(for: sound) {
                        HStack(spacing: 2.5) {
                            Image(systemName: "arrow.down.circle").font(.system(size: 10))
                            Text("\(stats.installs)").monospacedDigit()
                        }
                        .fixedSize()
                        .instantTooltip("已安装 \(stats.installs) 次")
                        HStack(spacing: 2.5) {
                            Image(systemName: "bookmark").font(.system(size: 10))
                            Text("\(stats.favorites)").monospacedDigit()
                        }
                        .fixedSize()
                        .instantTooltip("已收藏 \(stats.favorites) 次")
                    }
                }
                .font(.system(size: 11))
                .foregroundColor(UI.muted)
                .frame(maxWidth: .infinity, alignment: .leading)

                if sound.personal && !sound.isOfficial {
                    HStack(spacing: 4) {
                        if sharedMatch == nil {
                            Button {
                                uploadPreselectedID = sound.id
                                showUploadSheet = true
                            } label: {
                                Image(systemName: "arrow.up.circle")
                                    .font(.system(size: 11.5, weight: .semibold))
                                    .foregroundColor(UI.accent)
                                    .frame(width: 24, height: 24)
                                    .background(UI.accent.opacity(0.09), in: RoundedRectangle(cornerRadius: 6))
                                    .contentShape(Rectangle())
                            }.buttonStyle(.borderless)
                                .instantTooltip("上传分享到社区市场")
                                .accessibilityLabel("上传分享：" + sound.title)
                        }
                        Button { session.openTrim(for: sound) } label: {
                            Image(systemName: "scissors")
                                .font(.system(size: 11, weight: .semibold))
                                .foregroundColor(UI.muted)
                                .frame(width: 24, height: 24)
                                .background(Color.black.opacity(0.04), in: RoundedRectangle(cornerRadius: 6))
                                .contentShape(Rectangle())
                        }.buttonStyle(.borderless)
                            .instantTooltip("裁剪音频片段（最长 2 秒）")
                            .accessibilityLabel("裁剪：" + sound.title)
                        Button {
                            renameText = sound.title
                            renameError = ""
                            renamingSound = sound
                        } label: {
                            Image(systemName: "pencil")
                                .font(.system(size: 11, weight: .semibold))
                                .foregroundColor(UI.muted)
                                .frame(width: 24, height: 24)
                                .background(Color.black.opacity(0.04), in: RoundedRectangle(cornerRadius: 6))
                                .contentShape(Rectangle())
                        }.buttonStyle(.borderless)
                            .instantTooltip("重命名")
                            .accessibilityLabel("重命名：" + sound.title)
                        Button { deletingSound = sound } label: {
                            Image(systemName: "trash")
                                .font(.system(size: 11, weight: .semibold))
                                .foregroundColor(UI.muted)
                                .frame(width: 24, height: 24)
                                .background(Color.black.opacity(0.04), in: RoundedRectangle(cornerRadius: 6))
                                .contentShape(Rectangle())
                        }.buttonStyle(.borderless)
                            .instantTooltip("删除本地音频")
                            .accessibilityLabel("删除：" + sound.title)
                    }
                } else if sound.isCommunity && sound.owned && !sound.isOfficial {
                    Button { withdrawingSound = sound } label: {
                        Image(systemName: "trash")
                            .font(.system(size: 11, weight: .semibold))
                            .foregroundColor(UI.muted)
                            .frame(width: 24, height: 24)
                            .background(Color.black.opacity(0.04), in: RoundedRectangle(cornerRadius: 6))
                            .contentShape(Rectangle())
                    }.buttonStyle(.borderless)
                        .instantTooltip("从社区市场撤回")
                        .accessibilityLabel("撤回：" + sound.title)
                }
            }
            .padding(.horizontal, 12)
            .frame(height: 34)
            .background(Color.black.opacity(0.018))
        }
        .background(.white)
        .clipShape(RoundedRectangle(cornerRadius: 11))
        .overlay(RoundedRectangle(cornerRadius: 11).strokeBorder(selected ? UI.accent : UI.line))
    }
}

private struct AudioTrimSheet: View {
    @ObservedObject var session: AudioMarketSession
    let request: AudioTrimRequest
    @State private var selection: AudioTrimSelection
    @State private var peaks: [Float] = []
    @State private var zoomed = false
    @State private var viewStart = 0.0
    @State private var error = ""

    private static let durationPresets: [(label: String, seconds: Double)] = [
        ("0.35s", 0.350),
        ("0.5s", 0.500),
        ("1.0s", 1.000),
        ("1.5s", 1.500),
        ("2.0s", 2.000),
    ]

    init(session: AudioMarketSession, request: AudioTrimRequest) {
        self.session = session
        self.request = request
        _selection = State(initialValue: AudioTrimSelection(duration: request.duration))
        _zoomed = State(initialValue: request.duration > 6.0)
    }

    private var playing: Bool { session.playingID == request.id.uuidString }
    private var canZoom: Bool { request.duration > 4.0 }
    private var zoomSpan: Double { min(request.duration, 4.0) }
    private var viewRange: Range<Double> {
        guard zoomed && canZoom else { return 0..<request.duration }
        let clampedStart = min(max(0, viewStart), max(0, request.duration - zoomSpan))
        return clampedStart..<min(request.duration, clampedStart + zoomSpan)
    }

    private func centerViewportOnSelection() {
        guard zoomed && canZoom else { return }
        let center = (selection.start + selection.end) / 2
        viewStart = min(max(0, center - zoomSpan / 2), max(0, request.duration - zoomSpan))
    }

    private func keepSelectionVisible() {
        guard zoomed && canZoom else { return }
        if selection.start < viewRange.lowerBound || selection.end > viewRange.upperBound {
            centerViewportOnSelection()
        }
    }

    var body: some View {
        let lenMS = selection.lengthMS
        let exceedsLegacy = lenMS > 350
        return VStack(alignment: .leading, spacing: 13) {
            HStack(alignment: .firstTextBaseline) {
                Text(request.isEditingExisting ? "重新裁剪快门声" : "裁剪快门声")
                    .font(.system(size: 20, weight: .bold))
                Spacer()
                Text(String(format: "源文件 %.2f 秒 · 最长可裁 2.00 秒", request.duration))
                    .font(.system(size: 11)).foregroundColor(UI.muted).monospacedDigit()
            }
            Text(request.title).font(.system(size: 13, weight: .medium)).lineLimit(1)

            HStack(spacing: 12) {
                Button {
                    if playing { session.stopPreview() }
                    else { perform { try session.previewTrim(request, range: selection.range) } }
                } label: {
                    Image(systemName: playing ? "pause.fill" : "play.fill")
                        .font(.system(size: 15, weight: .semibold))
                        .frame(width: 38, height: 38)
                        .foregroundColor(UI.accent)
                        .background(UI.accent.opacity(0.09), in: RoundedRectangle(cornerRadius: 8))
                }
                .buttonStyle(.plain)
                .help(playing ? "停止试听" : "试听选区")
                .accessibilityLabel(playing ? "停止试听" : "试听选区")
                TimelineView(.animation(minimumInterval: 1.0 / 30, paused: !playing)) { _ in
                    AudioTrimTimeline(
                        selection: $selection,
                        peaks: peaks,
                        viewRange: viewRange,
                        progress: session.trimPlaybackFraction(request)
                    )
                }
                .frame(height: 96)
            }

            if canZoom {
                HStack(spacing: 10) {
                    AudioTrimOverviewBar(
                        duration: request.duration,
                        selection: selection,
                        viewRange: viewRange,
                        peaks: peaks,
                        isZoomed: zoomed
                    ) { targetTime in
                        if zoomed {
                            viewStart = min(max(0, targetTime - zoomSpan / 2), max(0, request.duration - zoomSpan))
                        } else {
                            selection.jumpCenter(to: targetTime)
                        }
                    }
                    .frame(height: 22)
                    Button {
                        zoomed.toggle()
                        if zoomed { centerViewportOnSelection() }
                    } label: {
                        Label(zoomed ? "全景" : "局部放大", systemImage: zoomed ? "minus.magnifyingglass" : "plus.magnifyingglass")
                            .font(.system(size: 11, weight: .medium))
                    }
                    .buttonStyle(.bordered).controlSize(.small)
                    .help(zoomed ? "切回完整音频视图" : "放大到 4 秒窗口精细裁剪")
                }
            }

            HStack(spacing: 6) {
                Text("快捷时长").font(.system(size: 11, weight: .semibold)).foregroundColor(UI.muted)
                ForEach(Self.durationPresets, id: \.seconds) { preset in
                    if preset.seconds <= request.duration + 0.005 {
                        let active = abs(selection.length - preset.seconds) <= 0.006
                        Button(preset.label) {
                            selection.setLength(preset.seconds)
                            keepSelectionVisible()
                        }
                        .buttonStyle(.bordered).controlSize(.small)
                        .tint(active ? UI.accent : nil)
                    }
                }
                if request.duration <= AudioMarketSession.cameraClipDuration + 0.001 {
                    let isFull = selection.start <= 0.005 && abs(selection.end - request.duration) <= 0.005
                    Button("全长") {
                        selection.moveStart(to: 0)
                        selection.moveEnd(to: request.duration)
                    }
                    .buttonStyle(.bordered).controlSize(.small)
                    .tint(isFull ? UI.accent : nil)
                }
                Spacer()
                Text(exceedsLegacy ? "已选 \(lenMS) / 2000 ms · 需新版固件" : "已选 \(lenMS) / 2000 ms · 兼容新旧固件")
                    .font(.system(size: 11, weight: .medium)).monospacedDigit()
                    .foregroundColor(exceedsLegacy ? UI.amber : UI.accent)
            }

            HStack(spacing: 14) {
                HStack(spacing: 4) {
                    Text("起点 \(time(selection.start))").font(.system(size: 12)).monospacedDigit()
                    Button("-50ms") { selection.moveStart(to: selection.start - 0.050); keepSelectionVisible() }
                        .buttonStyle(.bordered).controlSize(.mini)
                    Button("+50ms") { selection.moveStart(to: selection.start + 0.050); keepSelectionVisible() }
                        .buttonStyle(.bordered).controlSize(.mini)
                }
                HStack(spacing: 4) {
                    Text("终点 \(time(selection.end))").font(.system(size: 12)).monospacedDigit()
                    Button("-50ms") { selection.moveEnd(to: selection.end - 0.050); keepSelectionVisible() }
                        .buttonStyle(.bordered).controlSize(.mini)
                    Button("+50ms") { selection.moveEnd(to: selection.end + 0.050); keepSelectionVisible() }
                        .buttonStyle(.bordered).controlSize(.mini)
                }
                Spacer()
            }

            Text("拖动两端手柄或点击快捷时长调整 10 ms～2.00 s 片段，点击空白处可快速定位。超过 350 ms 需将相机自定义快门声固件更新至最新版。")
                .font(.system(size: 11)).foregroundColor(UI.muted)
            if !error.isEmpty {
                Text(error).font(.system(size: 12)).foregroundColor(UI.amber).textSelection(.enabled)
            }
            HStack(spacing: 8) {
                Spacer()
                Button { session.trimRequest = nil } label: { Text("取消").frame(width: 68) }
                    .buttonStyle(.bordered).keyboardShortcut(.cancelAction)
                Button {
                    perform { try session.saveTrim(request, range: selection.range) }
                } label: { Text("保存").frame(width: 68) }
                    .buttonStyle(.borderedProminent).tint(UI.accent).keyboardShortcut(.defaultAction)
            }
            .controlSize(.large)
        }
        .padding(24)
        .frame(width: 640)
        .task(id: request.id) {
            do { peaks = try await AudioMarketSession.trimWaveform(request.url) }
            catch is CancellationError {}
            catch { self.error = "读取波形失败：\(error.localizedDescription)" }
        }
        .onChange(of: selection) { _ in session.stopPreview(); error = "" }
        .onDisappear { session.stopPreview() }
    }

    private func time(_ seconds: Double) -> String { String(format: "%.3f 秒", seconds) }

    private func perform(_ action: () throws -> Void) {
        error = ""
        do { try action() }
        catch let failure { error = failure.localizedDescription }
    }
}

private struct AudioTrimOverviewBar: View {
    let duration: Double
    let selection: AudioTrimSelection
    let viewRange: Range<Double>
    let peaks: [Float]
    let isZoomed: Bool
    let onScrub: (Double) -> Void

    var body: some View {
        GeometryReader { proxy in
            let w = max(1, proxy.size.width)
            let h = proxy.size.height
            let selLeft = w * selection.start / max(0.001, duration)
            let selRight = w * selection.end / max(0.001, duration)
            let vpLeft = w * viewRange.lowerBound / max(0.001, duration)
            let vpRight = w * viewRange.upperBound / max(0.001, duration)
            ZStack(alignment: .topLeading) {
                RoundedRectangle(cornerRadius: 5).fill(Color.black.opacity(0.045))
                Canvas { context, size in
                    guard !peaks.isEmpty else { return }
                    let mid = size.height / 2
                    let step = max(1, peaks.count / 120)
                    var path = Path()
                    var idx = 0
                    while idx < peaks.count {
                        let end = min(peaks.count, idx + step)
                        let peak = peaks[idx..<end].max() ?? 0
                        let x = size.width * (Double(idx) + Double(step) * 0.5) / Double(peaks.count)
                        let amp = max(0.8, CGFloat(peak) * (mid - 3))
                        path.move(to: CGPoint(x: x, y: mid - amp))
                        path.addLine(to: CGPoint(x: x, y: mid + amp))
                        idx += step
                    }
                    context.stroke(path, with: .color(UI.muted.opacity(0.42)), lineWidth: 1)
                }.allowsHitTesting(false)
                if isZoomed {
                    RoundedRectangle(cornerRadius: 4)
                        .fill(UI.ink.opacity(0.09))
                        .overlay(RoundedRectangle(cornerRadius: 4).strokeBorder(UI.ink.opacity(0.35), lineWidth: 1))
                        .frame(width: max(10, vpRight - vpLeft), height: h - 2)
                        .position(x: (vpLeft + vpRight) / 2, y: h / 2)
                        .allowsHitTesting(false)
                }
                RoundedRectangle(cornerRadius: 2)
                    .fill(UI.accent.opacity(0.65))
                    .frame(width: max(3, selRight - selLeft), height: h - 4)
                    .position(x: (selLeft + selRight) / 2, y: h / 2)
                    .allowsHitTesting(false)
            }
            .contentShape(Rectangle())
            .gesture(
                DragGesture(minimumDistance: 0)
                    .onChanged { value in
                        let frac = min(1, max(0, value.location.x / w))
                        onScrub(frac * duration)
                    }
            )
        }
    }
}

private struct AudioTrimTimeline: View {
    @Binding var selection: AudioTrimSelection
    let peaks: [Float]
    let viewRange: Range<Double>
    let progress: Double?
    @State private var dragOrigin: AudioTrimSelection?
    private let inset: CGFloat = 22

    private enum DragPart { case start, end, region }

    var body: some View {
        GeometryReader { proxy in
            let width = max(1, proxy.size.width - 2 * inset)
            let height = proxy.size.height
            let span = max(0.001, viewRange.upperBound - viewRange.lowerBound)
            let rawLeft = inset + width * (selection.start - viewRange.lowerBound) / span
            let rawRight = inset + width * (selection.end - viewRange.lowerBound) / span
            let left = min(inset + width, max(inset, rawLeft))
            let right = min(inset + width, max(inset, rawRight))
            let showStartHandle = rawLeft >= inset - 6 && rawLeft <= inset + width + 6
            let showEndHandle = rawRight >= inset - 6 && rawRight <= inset + width + 6
            ZStack(alignment: .topLeading) {
                RoundedRectangle(cornerRadius: 8).fill(UI.accent.opacity(0.055))
                    .contentShape(Rectangle())
                    .gesture(
                        DragGesture(minimumDistance: 0)
                            .onEnded { value in
                                guard abs(value.translation.width) < 4 else { return }
                                let frac = min(1, max(0, (value.location.x - inset) / width))
                                let target = viewRange.lowerBound + frac * span
                                selection.jumpCenter(to: target)
                            }
                    )
                if right > left {
                    Rectangle()
                        .fill(UI.accent.opacity(0.18))
                        .frame(width: max(2, right - left), height: height - 6)
                        .position(x: (left + right) / 2, y: height / 2)
                        .allowsHitTesting(false)
                }
                Canvas { context, size in
                    guard !peaks.isEmpty else { return }
                    let middle = size.height / 2
                    let totalDur = max(0.001, selection.duration)
                    let startBin = max(0, min(peaks.count - 1, Int(floor(viewRange.lowerBound / totalDur * Double(peaks.count)))))
                    let endBin = max(startBin + 1, min(peaks.count, Int(ceil(viewRange.upperBound / totalDur * Double(peaks.count)))))
                    let visibleBins = endBin - startBin
                    let barCount = min(visibleBins, max(80, Int(width / 2)))
                    var selected = Path()
                    var unselected = Path()
                    for bar in 0..<barCount {
                        let b0 = startBin + (bar * visibleBins) / barCount
                        let b1 = max(b0 + 1, startBin + ((bar + 1) * visibleBins) / barCount)
                        var peak: Float = 0
                        for b in b0..<min(peaks.count, b1) { peak = max(peak, peaks[b]) }
                        let t = viewRange.lowerBound + (Double(bar) + 0.5) / Double(barCount) * span
                        let x = inset + width * (t - viewRange.lowerBound) / span
                        let amplitude = max(0.6, CGFloat(peak) * (middle - 10))
                        let top = CGPoint(x: x, y: middle - amplitude)
                        let bottom = CGPoint(x: x, y: middle + amplitude)
                        if t >= selection.start && t <= selection.end {
                            selected.move(to: top); selected.addLine(to: bottom)
                        } else {
                            unselected.move(to: top); unselected.addLine(to: bottom)
                        }
                    }
                    context.stroke(unselected, with: .color(UI.muted.opacity(0.48)), lineWidth: 1.2)
                    context.stroke(selected, with: .color(UI.accent), lineWidth: 1.2)
                }.allowsHitTesting(false)
                if let progress {
                    let playTime = selection.start + (selection.end - selection.start) * progress
                    let playX = inset + width * (playTime - viewRange.lowerBound) / span
                    if playX >= inset && playX <= inset + width {
                        Rectangle().fill(UI.ink)
                            .frame(width: 1.5, height: height - 8)
                            .position(x: playX, y: height / 2)
                            .allowsHitTesting(false)
                    }
                }
                if right > left {
                    Rectangle().fill(.clear).contentShape(Rectangle())
                        .frame(width: max(8, right - left), height: height)
                        .position(x: (left + right) / 2, y: height / 2)
                        .gesture(drag(.region, width: width, span: span))
                        .accessibilityHidden(true)
                }
                if showStartHandle {
                    handle(.start, width: width, span: span).position(x: left - 10.5, y: height / 2)
                }
                if showEndHandle {
                    handle(.end, width: width, span: span).position(x: right + 10.5, y: height / 2)
                }
            }
        }
    }

    private func handle(_ part: DragPart, width: CGFloat, span: Double) -> some View {
        let isStart = part == .start
        return RoundedRectangle(cornerRadius: 3)
            .fill(UI.accent)
            .frame(width: 9, height: 84)
            .overlay { Capsule().fill(.white.opacity(0.75)).frame(width: 2, height: 15) }
            .frame(width: 21, height: 92, alignment: isStart ? .trailing : .leading)
            .contentShape(Rectangle())
            .gesture(drag(part, width: width, span: span))
            .accessibilityLabel(isStart ? "选区起点" : "选区终点")
            .accessibilityValue(String(format: "%.3f 秒", isStart ? selection.start : selection.end))
            .accessibilityAdjustableAction { direction in
                let offset = direction == .increment ? 0.005 : -0.005
                if isStart { selection.moveStart(to: selection.start + offset) }
                else { selection.moveEnd(to: selection.end + offset) }
            }
    }

    private func drag(_ part: DragPart, width: CGFloat, span: Double) -> some Gesture {
        DragGesture(minimumDistance: 1, coordinateSpace: .global)
            .onChanged { value in
                if dragOrigin == nil { dragOrigin = selection }
                guard var origin = dragOrigin else { return }
                let delta = value.translation.width / width * span
                switch part {
                case .start: origin.moveStart(to: origin.start + delta)
                case .end: origin.moveEnd(to: origin.end + delta)
                case .region: origin.shift(by: delta)
                }
                selection = origin
            }
            .onEnded { _ in dragOrigin = nil }
    }
}

struct ShutterSoundInstallView: View {
    @ObservedObject var session: AudioMarketSession
    @ObservedObject var model: PreviewModel
    let sound: MarketSound
    let physical: Bool
    let onClose: () -> Void

    @State private var selectedSlot: Int
    @State private var userSelectedSlot = false
    @State private var targetNameInput: String
    @State private var installPrepareError = ""
    @State private var demoInstalledSlot: Int?
    @State private var downloadingCommunity = false
    @State private var recordedInstall = false

    init(session: AudioMarketSession, model: PreviewModel, sound: MarketSound, physical: Bool,
         onClose: @escaping () -> Void) {
        self.session = session
        self.model = model
        self.sound = sound
        self.physical = physical
        self.onClose = onClose
        let suggestedPhysical = model.audioCatalog?.slots?.first(where: { $0.status == "empty" })?.slot
        let initialSlot = physical ? (suggestedPhysical ?? 1) : (session.suggestedSlot ?? 1)
        _selectedSlot = State(initialValue: initialSlot)
        _targetNameInput = State(initialValue: AudioMarketSession.defaultCameraTargetName(for: sound))
    }

    private var slotsKnownInPhysical: Bool {
        guard let slots = model.audioCatalog?.slots, !slots.isEmpty else { return false }
        return slots.contains { $0.status != "unknown" }
    }

    private var selectedSlotInfo: (label: String, occupied: Bool, unknown: Bool) {
        if physical {
            if let row = model.audioCatalog?.slots?.first(where: { $0.slot == selectedSlot }) {
                if row.status == "empty" { return ("[空]", false, false) }
                if row.status == "unknown" { return ("[未读取]", false, true) }
                return (row.name, true, false)
            }
            return ("[未读取]", false, true)
        } else if let existing = session.slots.first(where: { $0.id == selectedSlot })?.sound {
            return (existing.title, true, false)
        } else {
            return ("[空]", false, false)
        }
    }

    private var needsOverwriteConfirmation: Bool {
        selectedSlotInfo.occupied || (physical && selectedSlotInfo.unknown)
    }

    private var physicalSucceeded: Bool {
        physical && model.audioExecute?.status == "completed" && model.audioExecute?.independent_readback == true
    }

    private var succeeded: Bool {
        physical ? physicalSucceeded : (demoInstalledSlot != nil)
    }

    private var inFlight: Bool {
        downloadingCommunity || model.audioImportFlowActive || model.audioPlanBusy || model.audioConfirmationBusy || model.audioExecuteBusy
    }

    private var canRenameTargetFile: Bool {
        if case .catalog = sound.source { return false }
        return true
    }

    private var trimmedTargetName: String {
        targetNameInput.trimmingCharacters(in: .whitespacesAndNewlines)
    }

    private var targetNameError: String? {
        guard canRenameTargetFile else { return nil }
        return AudioMarketSession.cameraSlotNameError(trimmedTargetName)
    }

    private var previewCameraFilename: String {
        if case .catalog(_, let soundID) = sound.source {
            return soundID
        }
        return trimmedTargetName.isEmpty ? AudioMarketSession.defaultCameraTargetName(for: sound) : trimmedTargetName
    }

    var body: some View {
        let info = selectedSlotInfo
        let isPlaying = session.playingID == sound.id || session.preparingID == sound.id
        return VStack(alignment: .leading, spacing: 14) {
            HStack(alignment: .top, spacing: 12) {
                VStack(alignment: .leading, spacing: 4) {
                    Text("安装到相机槽位").font(.system(size: 20, weight: .bold))
                    Text("\(sound.title) · \(sound.durationMS) 毫秒 · \(sound.author)")
                        .font(.system(size: 12)).foregroundColor(UI.muted)
                }
                Spacer()
                Button { session.preview(sound) } label: {
                    Label(isPlaying ? "停止试听" : "试听", systemImage: isPlaying ? "stop.fill" : "play.fill")
                }.buttonStyle(.bordered).controlSize(.small)
            }

            if canRenameTargetFile {
                VStack(alignment: .leading, spacing: 5) {
                    HStack(spacing: 8) {
                        Text("写入名称").font(.system(size: 12, weight: .semibold))
                        TextField("输入槽位名称（支持中文、英文、数字，无需 .wav）", text: $targetNameInput)
                            .textFieldStyle(.roundedBorder)
                            .disabled(inFlight || succeeded)
                    }
                    if let targetNameError, !trimmedTargetName.isEmpty {
                        Label(targetNameError, systemImage: "exclamationmark.triangle.fill")
                            .font(.system(size: 10)).foregroundColor(UI.amber)
                    } else {
                        Text("相机槽位将显示：\(previewCameraFilename)（支持中文 UTF-8，无需 .wav 后缀）")
                            .font(.system(size: 10)).foregroundColor(UI.muted)
                    }
                }
            }

            Divider()

            HStack {
                Text("选择目标槽位（1～10）").font(.system(size: 13, weight: .semibold))
                Text("默认 · 原厂（不可写入）")
                    .font(.system(size: 10)).foregroundColor(UI.muted)
                    .padding(.horizontal, 7).padding(.vertical, 2)
                    .background(Color.black.opacity(0.045), in: Capsule())
                Spacer()
                if physical {
                    Button(model.audioBusy ? "读取中…" : "刷新槽位") {
                        model.send("refresh_audio_slots")
                    }.buttonStyle(.bordered).controlSize(.small)
                        .disabled(model.isBusy || inFlight || model.state?.camera_disconnect != nil)
                }
            }

            LazyVGrid(columns: Array(repeating: GridItem(.flexible(), spacing: 8), count: 5), spacing: 8) {
                ForEach(1...10, id: \.self) { slot in
                    slotButton(slot)
                }
            }

            if physical && !model.audioSlotsError.isEmpty {
                importError("槽位读取失败：\(model.audioSlotsError)")
            } else if model.isCameraConnected && model.customSoundState == "error",
                      let reason = model.state?.custom_sound?.reason {
                importError(reason)
            } else if !model.canInstallAudioOnCamera {
                importError("相机未连接或自定义快门声未解锁，当前无法导入。")
            } else if physical && model.audioBusy && !slotsKnownInPhysical {
                HStack(spacing: 8) {
                    ProgressView().controlSize(.small)
                    Text("正在读取相机 10 个槽位，请稍候…").font(.system(size: 12)).foregroundColor(UI.muted)
                }
            } else if physical && !slotsKnownInPhysical {
                Label("尚未读取相机槽位内容，点击下方按钮将直接写入槽位 \(selectedSlot)。", systemImage: "info.circle")
                    .font(.system(size: 12)).foregroundColor(UI.amber)
                    .fixedSize(horizontal: false, vertical: true)
            } else if info.occupied {
                Label("槽位 \(selectedSlot) 当前已有「\(info.label)」，点击确认将直接覆盖原声音。", systemImage: "arrow.triangle.2.circlepath")
                    .font(.system(size: 12)).foregroundColor(UI.amber)
                    .fixedSize(horizontal: false, vertical: true)
            } else {
                Label("槽位 \(selectedSlot) 当前空闲，可直接导入。", systemImage: "checkmark.circle")
                    .font(.system(size: 12)).foregroundColor(UI.accent)
            }

            if inFlight {
                HStack(spacing: 8) {
                    ProgressView().controlSize(.small)
                    Text(downloadingCommunity ? "正在下载并校验社区快门声…" : (model.audioImportFlowMessage.isEmpty ? "正在执行声音导入…" : model.audioImportFlowMessage))
                        .font(.system(size: 12)).foregroundColor(UI.ink)
                }
                .padding(10).frame(maxWidth: .infinity, alignment: .leading)
                .background(UI.accent.opacity(0.06), in: RoundedRectangle(cornerRadius: 8))
            } else if physicalSucceeded, let exec = model.audioExecute {
                VStack(alignment: .leading, spacing: 4) {
                    Label("槽位 \(exec.target_slot ?? selectedSlot) 已写入「\(model.audioPlan?.candidate.filename ?? previewCameraFilename)」并通过独立回读验证。", systemImage: "checkmark.circle.fill")
                        .font(.system(size: 12, weight: .semibold)).foregroundColor(UI.accent)
                    if let notice = exec.restart_notice {
                        Text(notice)
                            .font(.system(size: 11)).foregroundColor(UI.accent)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    if exec.backup_cleanup_failed == true {
                        Text(exec.cleanup_warning ?? "注意：临时备份槽位清理未确认。")
                            .font(.system(size: 11)).foregroundColor(UI.amber)
                    }
                }
                .padding(10).frame(maxWidth: .infinity, alignment: .leading)
                .background(UI.accent.opacity(0.08), in: RoundedRectangle(cornerRadius: 8))
            } else if let slot = demoInstalledSlot, !physical {
                Label("已演示安装「\(trimmedTargetName.isEmpty ? sound.title : trimmedTargetName)」到槽位 \(slot)。", systemImage: "checkmark.circle.fill")
                    .font(.system(size: 12, weight: .semibold)).foregroundColor(UI.accent)
                    .padding(10).frame(maxWidth: .infinity, alignment: .leading)
                    .background(UI.accent.opacity(0.08), in: RoundedRectangle(cornerRadius: 8))
            } else if !installPrepareError.isEmpty {
                importError(installPrepareError)
                    .padding(10).frame(maxWidth: .infinity, alignment: .leading)
                    .background(UI.amber.opacity(0.08), in: RoundedRectangle(cornerRadius: 8))
            } else if physical && (!model.audioExecuteError.isEmpty || !model.audioPlanError.isEmpty || !model.audioConfirmationError.isEmpty) {
                let errText = !model.audioExecuteError.isEmpty ? model.audioExecuteError
                    : (!model.audioConfirmationError.isEmpty ? model.audioConfirmationError : model.audioPlanError)
                importError(errText)
                    .padding(10).frame(maxWidth: .infinity, alignment: .leading)
                    .background(UI.amber.opacity(0.08), in: RoundedRectangle(cornerRadius: 8))
            }

            HStack {
                if !succeeded {
                    Button("取消") { onClose() }.keyboardShortcut(.cancelAction).disabled(inFlight)
                    Spacer()
                    Button(needsOverwriteConfirmation ? "确认覆盖并导入" : "确认导入") {
                        performInstall()
                    }
                    .buttonStyle(PrimaryStyle(destructive: needsOverwriteConfirmation))
                    .disabled(!model.canInstallAudioOnCamera || model.isBusy || inFlight
                              || (canRenameTargetFile && (trimmedTargetName.isEmpty || targetNameError != nil)))
                } else {
                    Spacer()
                    Button("完成", action: onClose).buttonStyle(PrimaryStyle())
                }
            }.padding(.top, 4)
        }
        .padding(24)
        .frame(width: 580)
        .foregroundColor(UI.ink)
        .onAppear {
            model.ensureAudioSlotsLoaded()
            if physical, !userSelectedSlot,
               let empty = model.audioCatalog?.slots?.first(where: { $0.status == "empty" })?.slot {
                selectedSlot = empty
            }
        }
        .onChange(of: model.audioCatalog?.slots?.map(\.status)) { _ in
            guard physical, !userSelectedSlot else { return }
            if let empty = model.audioCatalog?.slots?.first(where: { $0.status == "empty" })?.slot {
                selectedSlot = empty
            }
        }
        .onChange(of: physicalSucceeded) { ok in
            if ok && !recordedInstall {
                recordedInstall = true
                session.recordVerifiedInstall(sound, eventID: model.state?.operation_id)
            }
        }
        .onDisappear { session.stopPreview() }
    }

    private func slotButton(_ slot: Int) -> some View {
        let isSelected = selectedSlot == slot
        let label: String = {
            if physical {
                if let row = model.audioCatalog?.slots?.first(where: { $0.slot == slot }) {
                    return row.status == "empty" ? "[空]" : row.name
                }
                return "[未读取]"
            }
            return session.slots.first(where: { $0.id == slot })?.sound?.title ?? "[空]"
        }()
        let filled = label != "[空]" && label != "[未读取]"
        return Button {
            guard !inFlight else { return }
            userSelectedSlot = true
            if selectedSlot != slot {
                selectedSlot = slot
                installPrepareError = ""
                demoInstalledSlot = nil
                model.resetAudioImportFlow()
            }
        } label: {
            VStack(alignment: .leading, spacing: 3) {
                Text("槽位 \(slot)")
                    .font(.system(size: 11, weight: .semibold).monospacedDigit())
                    .foregroundColor(isSelected ? UI.accent : UI.ink)
                Text(label)
                    .font(.system(size: 10))
                    .foregroundColor(filled ? UI.ink : UI.muted)
                    .lineLimit(1)
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(.horizontal, 8).padding(.vertical, 7)
            .background(isSelected ? UI.accent.opacity(0.11) : Color.black.opacity(0.025),
                        in: RoundedRectangle(cornerRadius: 8))
            .overlay(RoundedRectangle(cornerRadius: 8)
                .strokeBorder(isSelected ? UI.accent : UI.line, lineWidth: isSelected ? 1.5 : 1))
        }
        .buttonStyle(.plain)
        .disabled(inFlight)
    }

    private func importError(_ message: String) -> some View {
        HStack(alignment: .firstTextBaseline, spacing: 8) {
            Image(systemName: "exclamationmark.triangle.fill").accessibilityHidden(true)
            Text(message)
                .textSelection(.enabled)
                .fixedSize(horizontal: false, vertical: true)
        }
        .font(.system(size: 12))
        .foregroundColor(UI.amber)
    }

    private func performInstall() {
        session.stopPreview()
        demoInstalledSlot = nil
        installPrepareError = ""
        if physical {
            do {
                let validatedName = canRenameTargetFile
                    ? try AudioMarketSession.validatedCameraTargetName(trimmedTargetName)
                    : nil
                if case .community = sound.source {
                    downloadingCommunity = true
                    Task {
                        do {
                            let localURL = try await session.prepareCommunitySoundForInstall(sound)
                            downloadingCommunity = false
                            model.startMarketSoundImport(sound, slot: selectedSlot, targetName: validatedName, resolvedLocalURL: localURL)
                        } catch {
                            downloadingCommunity = false
                            installPrepareError = error.localizedDescription
                        }
                    }
                } else {
                    model.startMarketSoundImport(sound, slot: selectedSlot, targetName: validatedName)
                }
            } catch {
                installPrepareError = error.localizedDescription
            }
        } else {
            let expectedID = session.slots.first(where: { $0.id == selectedSlot })?.sound?.id
            let displayTitle = trimmedTargetName.isEmpty ? sound.title : trimmedTargetName
            let demoSound = MarketSound(
                id: sound.id,
                title: displayTitle,
                subtitle: sound.subtitle,
                author: sound.author,
                durationMS: sound.durationMS,
                tags: sound.tags,
                source: sound.source
            )
            if session.installDemo(demoSound, slot: selectedSlot, replacing: expectedID) {
                demoInstalledSlot = selectedSlot
            }
        }
    }
}

private struct CommunityUploadSheet: View {
    @ObservedObject var session: AudioMarketSession
    let initialSoundID: String?
    let onClose: () -> Void

    @State private var selectedID: String = ""
    @State private var title: String = ""
    @State private var descriptionText: String = ""
    @State private var author: String = ""
    @State private var tagsText: String = ""
    @State private var license: String = "CC0-1.0"
    @State private var agreed = false
    @State private var uploadError = ""

    private let licenses = ["CC0-1.0", "CC-BY-4.0", "CC-BY-SA-4.0", "MIT", "Apache-2.0"]

    private var selectedSound: MarketSound? {
        session.personalSounds.first(where: { $0.id == selectedID }) ?? session.personalSounds.first
    }

    private var trimmedTitle: String {
        title.trimmingCharacters(in: .whitespacesAndNewlines)
    }

    private var titleError: String? {
        guard !trimmedTitle.isEmpty else { return nil }
        if trimmedTitle.count > 60 { return "名称不能超过 60 个字符。" }
        return AudioMarketSession.cameraSlotNameError(trimmedTitle)
    }

    private var parsedTags: [String] {
        let parts = tagsText
            .replacingOccurrences(of: "，", with: ",")
            .replacingOccurrences(of: "、", with: ",")
            .split(separator: ",")
            .map { $0.trimmingCharacters(in: .whitespacesAndNewlines) }
            .filter { !$0.isEmpty }
        var seen = Set<String>()
        var out: [String] = []
        for tag in parts {
            let key = tag.lowercased()
            if !seen.contains(key) {
                seen.insert(key)
                out.append(tag)
            }
        }
        return out
    }

    private var duplicateInMarket: MarketSound? {
        selectedSound.flatMap { session.duplicateCommunitySound(for: $0) }
    }

    private var canSubmit: Bool {
        selectedSound != nil && duplicateInMarket == nil && !trimmedTitle.isEmpty && titleError == nil && parsedTags.count <= 5 && agreed && !session.uploadingSound
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            Text("上传自定义快门声").font(.system(size: 19, weight: .bold))
            Text("将已裁剪的 24000 Hz / 16 位单声道快门声分享到社区市场。无需账号，本机会自动保存撤回凭证。")
                .font(.system(size: 12)).foregroundColor(UI.muted)

            if session.personalSounds.isEmpty {
                VStack(spacing: 10) {
                    Text("「我的音频」中还没有可上传的本地快门声")
                        .font(.system(size: 13, weight: .semibold))
                    Text("请先导入并裁剪一段音频（支持 MP3、M4A、WAV 等，最长 2 秒），保存后再上传分享。")
                        .font(.system(size: 11)).foregroundColor(UI.muted)
                        .multilineTextAlignment(.center)
                    Button("先导入本地音频") {
                        onClose()
                        DispatchQueue.main.async { session.upload() }
                    }.buttonStyle(PrimaryStyle())
                }
                .frame(maxWidth: .infinity)
                .padding(.vertical, 24)
            } else {
                HStack(spacing: 8) {
                    Text("选择音频").font(.system(size: 12, weight: .semibold)).frame(width: 68, alignment: .leading)
                    Picker("选择音频", selection: $selectedID) {
                        ForEach(session.personalSounds) { item in
                            Text("\(item.title)（\(item.durationMS) 毫秒）").tag(item.id)
                        }
                    }
                    .labelsHidden()
                    .onChange(of: selectedID) { newID in
                        if let found = session.personalSounds.first(where: { $0.id == newID }) {
                            title = found.title
                        }
                    }
                    if let sound = selectedSound {
                        let playing = session.playingID == sound.id
                        Button { session.preview(sound) } label: {
                            Label(playing ? "停止" : "试听", systemImage: playing ? "stop.fill" : "play.fill")
                        }.buttonStyle(.bordered).controlSize(.small)
                    }
                }
                if let dup = duplicateInMarket {
                    Label("市场中已存在完全相同的快门声「\(dup.title)」，请勿重复上传。", systemImage: "exclamationmark.triangle.fill")
                        .font(.system(size: 11)).foregroundColor(UI.amber)
                        .padding(.horizontal, 10).padding(.vertical, 8)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .background(UI.amber.opacity(0.09), in: RoundedRectangle(cornerRadius: 8))
                }

                VStack(alignment: .leading, spacing: 4) {
                    HStack(spacing: 8) {
                        Text("声音名称").font(.system(size: 12, weight: .semibold)).frame(width: 68, alignment: .leading)
                        TextField("必填，1～60 字（将同时作为默认相机槽位名）", text: $title)
                            .textFieldStyle(.roundedBorder)
                    }
                    if let err = titleError {
                        Label(err, systemImage: "exclamationmark.triangle.fill")
                            .font(.system(size: 10)).foregroundColor(UI.amber).padding(.leading, 76)
                    }
                }

                HStack(spacing: 8) {
                    Text("简介").font(.system(size: 12, weight: .semibold)).frame(width: 68, alignment: .leading)
                    TextField("选填，简单描述声音特点（最多 200 字）", text: $descriptionText)
                        .textFieldStyle(.roundedBorder)
                }

                HStack(spacing: 8) {
                    Text("作者昵称").font(.system(size: 12, weight: .semibold)).frame(width: 68, alignment: .leading)
                    TextField("选填，留空显示为「匿名」", text: $author)
                        .textFieldStyle(.roundedBorder)
                }

                VStack(alignment: .leading, spacing: 4) {
                    HStack(spacing: 8) {
                        Text("标签").font(.system(size: 12, weight: .semibold)).frame(width: 68, alignment: .leading)
                        TextField("选填，逗号分隔，如：机械, 复古, 清脆（最多 5 个）", text: $tagsText)
                            .textFieldStyle(.roundedBorder)
                    }
                    if parsedTags.count > 5 {
                        Label("最多填写 5 个标签。", systemImage: "exclamationmark.triangle.fill")
                            .font(.system(size: 10)).foregroundColor(UI.amber).padding(.leading, 76)
                    }
                }

                HStack(spacing: 8) {
                    Text("共享协议").font(.system(size: 12, weight: .semibold)).frame(width: 68, alignment: .leading)
                    Picker("共享协议", selection: $license) {
                        ForEach(licenses, id: \.self) { Text($0).tag($0) }
                    }
                    .labelsHidden()
                    .frame(width: 150)
                    Spacer()
                }

                Toggle("我确认该音频不包含侵权或违规内容，同意按所选协议公开分享给所有用户", isOn: $agreed)
                    .toggleStyle(BrandCheckboxStyle())
                    .font(.system(size: 11))
            }

            if !uploadError.isEmpty {
                Label(uploadError, systemImage: "exclamationmark.triangle.fill")
                    .font(.system(size: 11)).foregroundColor(UI.amber)
                    .fixedSize(horizontal: false, vertical: true)
            }

            HStack {
                Button("取消") { onClose() }
                    .keyboardShortcut(.cancelAction)
                    .disabled(session.uploadingSound)
                Spacer()
                if !session.personalSounds.isEmpty {
                    Button {
                        guard let sound = selectedSound else { return }
                        uploadError = ""
                        Task {
                            do {
                                _ = try await session.uploadPersonalSound(
                                    sound,
                                    title: trimmedTitle,
                                    description: descriptionText,
                                    author: author,
                                    tags: parsedTags,
                                    license: license
                                )
                                session.category = "社区分享"
                                onClose()
                            } catch {
                                uploadError = error.localizedDescription
                            }
                        }
                    } label: {
                        HStack(spacing: 6) {
                            if session.uploadingSound { ProgressView().controlSize(.small) }
                            Text(session.uploadingSound ? "正在上传…" : "发布到市场")
                        }
                    }
                    .buttonStyle(PrimaryStyle())
                    .disabled(!canSubmit)
                }
            }.padding(.top, 4)
        }
        .padding(24)
        .frame(width: 520)
        .foregroundColor(UI.ink)
        .onAppear {
            let chosen = session.personalSounds.first(where: { $0.id == initialSoundID }) ?? session.personalSounds.first
            if let chosen {
                selectedID = chosen.id
                title = chosen.title
            }
        }
        .onDisappear { session.stopPreview() }
    }
}

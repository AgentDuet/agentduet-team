import SwiftUI

/// The hub (2026-09-29), on the Contacts layout: a plain list on the left — the Personal Assistant
/// pinned first, then everyone who has called or written — and the chosen one in a rounded box on
/// the right, with the message box at its foot. The toolbar holds AgentDuet's own controls.
struct HubView: View {
    @ObservedObject var model: HubModel
    @ObservedObject var phone: PhoneModel

    var body: some View {
        VStack(spacing: 0) {
            CallBar(phone: phone, model: model)
            HStack(spacing: 0) {
                PeopleList(model: model, phone: phone)
                    .frame(width: 260)
                PersonBox(model: model, phone: phone)
                    .padding(10)
            }
        }
        .frame(minWidth: 820, minHeight: 520)
        // A CALL INTERRUPTS A RECORDING, and holds it paused until the call ends. (The player
        // lives only while this window does — closing it stops playback — so this is enough.)
        .onAppear { model.player.setBlocked(phone.busy) }
        .onChange(of: phone.busy) { model.player.setBlocked($0) }
        // CONTACTS' LOOK, AGENTDUET'S CONTROLS (Stanley, 2026-09-29): whether you can be heard,
        // answering here, and Settings.
        // TWO CONTROLS, EACH IN ITS OWN PILL, as Contacts groups its toolbar: answering here
        // (with whether you can be heard), and Settings. Side by side in one group they crowded.
        .toolbar {
            // THE CONNECTION, IN THE TITLE BAR beside the name (Stanley, 2026-09-29): whether
            // anything can reach you, and the way to change it — Settings at Account.
            // The window's own title is hidden (HubWindow), so the name and the status read in
            // order: "AgentDuet ● Connected".
            // A TITLE, NOT A BUTTON: macOS 26 puts every toolbar item in a glass pill, and the
            // name and status sat in one that ended at the last letter. No pill for the title.
            if #available(macOS 26.0, *) {
                ToolbarItem(placement: .navigation) { titleAndStatus }
                    .sharedBackgroundVisibility(.hidden)
            } else {
                ToolbarItem(placement: .navigation) { titleAndStatus }
            }
            // THE STRETCH the hidden title used to give, so the controls below keep to the right.
            if #available(macOS 26.0, *) { ToolbarSpacer(.flexible) }
            if model.carry {
                ToolbarItem(placement: .primaryAction) {
                    HStack(spacing: 8) {
                        MicLight(ok: model.micOK, reason: model.micReason)
                        // THE LABEL AS TEXT: a toolbar hides a toggle's own label.
                        Text("Answer Calls Here")
                        Toggle("Answer Calls Here", isOn: Binding(
                            get: { model.answerHere }, set: { model.setAnswerHere($0) }))
                            .toggleStyle(.switch).labelsHidden().controlSize(.small)
                    }
                    // ONE PILL, THE SYSTEM'S: macOS draws it around the item, and a capsule of our
                    // own inside it made a second, cramped border. The padding is its room.
                    .padding(.horizontal, 8)
                }
            }
            ToolbarItem(placement: .primaryAction) {
                Button { model.openSettings?(nil) } label: { Label("Settings", systemImage: "gearshape") }
                    .help("Settings")
            }
        }
    }
}

extension HubView {
    /// "AgentDuet ● Connected": the name, and whether anything can reach you — which opens
    /// Settings at Account, with the number on hover.
    var titleAndStatus: some View {
        HStack(spacing: 10) {
            Text(Edition.product).font(.headline).fixedSize()
            // NO LINE IN AGENTDUET AI, so nothing to say about one.
            if Edition.calls {
            Button { model.openSettings?("account") } label: {
                HStack(spacing: 6) {
                    Circle().fill(model.connected ? Color.green : Color.secondary)
                        .frame(width: 7, height: 7)
                    // ITS OWN WIDTH: the toolbar gives an item a width, and cut
                    // "Connected" to "Connect…".
                    Text(model.connection).foregroundStyle(.secondary).fixedSize()
                }
            }
            .buttonStyle(.plain)
            .help(model.connected && !model.myNumber.isEmpty ? model.myNumber : model.connection)
            }
        }
    }
}

// MARK: - the microphone light

/// Green when you can be heard, red when not, and the reason the moment the pointer is over it —
/// a tooltip waits a second, which is a second too long for the one thing it explains.
private struct MicLight: View {
    let ok: Bool
    let reason: String
    @StateObject private var hovering = Local(false)

    var body: some View {
        Image(systemName: ok ? "mic.fill" : "mic.slash.fill")
            .foregroundStyle(ok ? Color.green : Color.red)
            .onHover { hovering.value = $0 }
            .popover(isPresented: $hovering.value, arrowEdge: .bottom) {
                Text(reason).padding(.horizontal, 12).padding(.vertical, 8)
            }
    }
}

// MARK: - the call bar

/// A call ringing here, or live: who, how long, and what can be done about it.
private struct CallBar: View {
    @ObservedObject var phone: PhoneModel
    @ObservedObject var model: HubModel

    var body: some View {
        if phone.state == "ringing" || phone.state == "live" {
            HStack(spacing: 10) {
                Image(systemName: "phone.fill").foregroundStyle(.green)
                Text(phone.state == "ringing" ? "Incoming call"
                     : phone.mine ? "On a call with" : "Answered in another window")
                Text(name).bold()
                if phone.state == "live" { Elapsed(since: phone.since).foregroundStyle(.secondary) }
                if !phone.error.isEmpty { Text(phone.error).foregroundStyle(.red) }
                Spacer()
                if phone.state == "ringing" {
                    Button("Decline") { phone.decline() }
                    Button("Answer") { phone.answer() }.keyboardShortcut(.defaultAction).tint(.green)
                        .buttonStyle(.borderedProminent)
                } else if phone.mine {
                    Button(phone.muted ? "Unmute" : "Mute") { phone.muted.toggle() }
                    Button("Hang Up") { phone.hangUp() }.tint(.red).buttonStyle(.borderedProminent)
                }
            }
            .padding(.horizontal, 16).padding(.vertical, 10)
            .background(Color.green.opacity(0.12))
        } else if !phone.error.isEmpty {
            // THE ANSWER FAILED and the call passed through: the bar stays to say why, or the
            // owner sees nothing happen while the caller keeps ringing.
            HStack(spacing: 10) {
                Image(systemName: "exclamationmark.triangle.fill").foregroundStyle(.orange)
                Text("Could not answer").bold()
                Text(phone.error).foregroundStyle(.secondary)
                Spacer()
                if phone.needsMicSetting { Button("Open System Settings") { phone.openMicSettings() } }
                Button("Dismiss") { phone.dismissError() }
            }
            .padding(.horizontal, 16).padding(.vertical, 10)
            .background(Color.orange.opacity(0.12))
        }
    }

    /// The caller's name where there is one.
    private var name: String {
        if let p = model.people.first(where: { $0.str("who") == phone.from }) { return HubModel.name(p) }
        return phone.from
    }
}

private struct Elapsed: View {
    let since: Double
    var body: some View {
        TimelineView(.periodic(from: .now, by: 1)) { ctx in
            let s = max(0, Int(ctx.date.timeIntervalSince1970 - since))
            Text(String(format: "%d:%02d", s / 60, s % 60)).monospacedDigit()
        }
    }
}

// MARK: - the list

private struct PeopleList: View {
    @ObservedObject var model: HubModel
    @ObservedObject var phone: PhoneModel

    /// THE ASSISTANT AND THE SEARCH STAY; ONLY THE PEOPLE SCROLL (Stanley, 2026-09-30). The search
    /// sits where the separator was — the assistant's row is set apart enough by its own look.
    var body: some View {
        VStack(spacing: 6) {
            // AGENTDUET TEAM: THE EMPLOYEES FIRST (Stanley, 2026-10-23), each opening their own
            // callers. The list of people below is then that one line's.
            if true && model.line == nil {
                LineList(model: model, row: row)
            } else {
            if true, let line = model.line {
                row(on: false, tap: { model.pickLine(nil) }) {
                    HStack(spacing: 6) {
                        Image(systemName: "chevron.left").font(.caption.weight(.semibold))
                        Text(HubModel.lineName(model.lines.first { $0.str("line") == line }
                                               ?? ["line": line]))
                            .font(.body.weight(.semibold)).lineLimit(1)
                        Spacer()
                    }
                    .padding(.vertical, 6)
                }
            }
            SearchField(text: $model.search)
            ScrollView {
                LazyVStack(spacing: 2) {
                    ForEach(everyone.indices, id: \.self) { i in
                        let p = everyone[i]
                        let on = p.str("who") == model.picked
                        row(on: on, tap: { model.pick(p.str("who")) }) {
                            PersonRow(person: p, picked: on, onCall: phone.onACall(p.str("who")))
                        }
                    }
                    if everyone.isEmpty && noHits {
                        Text(model.search.isEmpty ? "Nobody yet." : "No one matches.")
                            .foregroundStyle(.secondary).padding(.top, 8)
                    }
                }
            }
            }
        }
        .padding(8)
    }

    private var noHits: Bool {
        return true
    }

    /// EVERYONE, plus anyone on a call right now who has no history yet — a first-time caller
    /// has no row until the call is filed, and the whole point is to show them while it is on.
    private var everyone: [JSON] {
        var list = model.shown
        // A caller on the line is shown whatever the search: they are why the window came forward.
        for c in phone.live.values where !c.ended && !list.contains(where: { $0.str("who") == c.who }) {
            list.insert(["who": c.who, "display": "", "calls": [JSON](), "messages": [JSON](), "last": ""], at: 0)
        }
        return list
    }

    /// ROWS WITH THEIR OWN HIGHLIGHT, as Contacts draws them: a rounded grey band on the chosen one.
    private func row<C: View>(on: Bool, tap: @escaping () -> Void, @ViewBuilder _ content: () -> C) -> some View {
        content()
            .padding(.horizontal, 8)
            .background(RoundedRectangle(cornerRadius: 8, style: .continuous)
                .fill(on ? Color.primary.opacity(0.12) : Color.clear))
            .contentShape(Rectangle())
            .onTapGesture(perform: tap)
    }
}

/// AgentDuet Team's employees: one row per line, with how many calls and people it has.
private struct LineList<R: View>: View {
    @ObservedObject var model: HubModel
    let row: (Bool, @escaping () -> Void, () -> AnyView) -> R

    init(model: HubModel, row: @escaping (Bool, @escaping () -> Void, () -> AnyView) -> R) {
        self.model = model
        self.row = row
    }

    var body: some View {
        ScrollView {
            LazyVStack(spacing: 2) {
                ForEach(model.lines.indices, id: \.self) { i in
                    let l = model.lines[i]
                    row(false, { model.pickLine(l.str("line")) }) {
                        AnyView(HStack(spacing: 10) {
                            Image(systemName: "person.crop.circle").font(.system(size: 26))
                                .foregroundStyle(.secondary)
                            VStack(alignment: .leading, spacing: 1) {
                                Text(HubModel.lineName(l)).lineLimit(1)
                                Text(Self.counts(l)).font(.caption).foregroundStyle(.secondary)
                            }
                            Spacer()
                        }
                        .padding(.vertical, 6))
                    }
                }
                if model.lines.isEmpty {
                    Text("No calls yet.").foregroundStyle(.secondary).padding(.top, 8)
                }
            }
        }
    }

    static func counts(_ l: JSON) -> String {
        let c = Int(l.num("calls")), p = Int(l.num("people"))
        return "\(c) call\(c == 1 ? "" : "s") · \(p) \(p == 1 ? "person" : "people")"
    }
}


private struct PersonRow: View {
    let person: JSON
    let picked: Bool
    let onCall: Bool

    var body: some View {
        HStack(spacing: 10) {
            Avatar(person: person, size: 32)
            VStack(alignment: .leading, spacing: 2) {
                Text(HubModel.name(person)).font(.body.weight(.semibold)).lineLimit(1)
                if onCall {
                    Label("On a call", systemImage: "phone.fill").font(.caption).foregroundStyle(.green)
                } else {
                    Text("\(HubModel.counts(person)) · \(HubModel.when(person.str("last")))")
                        .font(.caption).foregroundStyle(.secondary).lineLimit(1)
                }
            }
            Spacer(minLength: 4)
            // NEW SINCE LAST LOOKED, until the owner opens that person.
            let unread = Int(person.num("unread"))
            if unread > 0 && !picked {
                Text(unread > 99 ? "99+" : "\(unread)")
                    .font(.caption2.bold()).foregroundStyle(.white)
                    .padding(.horizontal, 6).padding(.vertical, 2)
                    .background(Capsule().fill(Color.blue))
            }
        }
        .padding(.vertical, 6)
    }
}

/// Initials where there is a name; a person glyph for a bare number.
private struct Avatar: View {
    let person: JSON
    let size: CGFloat

    var body: some View {
        let initials = HubModel.initials(person)
        ZStack {
            Circle().fill(LinearGradient(colors: [Color(white: 0.62), Color(white: 0.45)],
                                         startPoint: .top, endPoint: .bottom))
            if initials.isEmpty {
                Image(systemName: "person.fill").font(.system(size: size * 0.5)).foregroundStyle(.white)
            } else {
                Text(initials).font(.system(size: size * 0.4, weight: .semibold)).foregroundStyle(.white)
            }
        }
        .frame(width: size, height: size)
    }
}

/// The list's search, drawn as Contacts draws its own: a rounded pill with the magnifier, as
/// tall as the rows around it. (AppKit's search field keeps a fixed height, which sat cramped.)
/// Cmd-F comes to it; Esc clears it and leaves.
private struct SearchField: View {
    @Binding var text: String
    @FocusState private var focused: Bool

    var body: some View {
        HStack(spacing: 6) {
            Image(systemName: "magnifyingglass").foregroundStyle(.secondary)
            TextField("Search", text: $text).textFieldStyle(.plain).focused($focused)
            if !text.isEmpty {
                Button { text = "" } label: { Image(systemName: "xmark.circle.fill") }
                    .buttonStyle(.borderless).foregroundStyle(.secondary).help("Clear")
            }
        }
        .padding(.horizontal, 10)
        .frame(height: 30)
        .background(Capsule().fill(Color.primary.opacity(0.07)))
        .overlay(Capsule().strokeBorder(Color.accentColor.opacity(focused ? 0.6 : 0), lineWidth: 2))
        .onExitCommand { text = ""; focused = false }
        .background { Button("") { focused = true }.keyboardShortcut("f").opacity(0) }
        // NOT THE FIRST THING TYPED INTO: a window hands its first field the focus, which put the
        // owner's first keystrokes in the search rather than the message box.
        .onAppear { DispatchQueue.main.async { focused = false } }
    }
}

// MARK: - the box

private struct PersonBox: View {
    @ObservedObject var model: HubModel
    @ObservedObject var phone: PhoneModel

    var body: some View {
        ZStack {
            RoundedRectangle(cornerRadius: 14, style: .continuous)
                .fill(Color(nsColor: .controlBackgroundColor))
                .shadow(color: .black.opacity(0.12), radius: 3, y: 1)
            VStack(spacing: 0) {
                if let p = model.person {
                    Conversation(model: model, phone: phone, person: p)
                } else if let who = model.picked {
                    // A first-time caller, on a call: nothing filed yet but the call itself.
                    Conversation(model: model, phone: phone,
                                 person: ["who": who, "display": "", "calls": [JSON](), "messages": [JSON]()])
                } else {
                    // THE RECORDER, before anyone has called: there is no assistant to open on.
                    Text("Nobody yet.").foregroundStyle(.secondary)
                        .frame(maxWidth: .infinity, maxHeight: .infinity)
                }
            }
            .clipShape(RoundedRectangle(cornerRadius: 14, style: .continuous))
        }
    }
}

// MARK: - the message box



// MARK: - a person's conversation

private struct Conversation: View {
    @ObservedObject var model: HubModel
    @ObservedObject var phone: PhoneModel
    let person: JSON
    @StateObject private var editing = Local(false)
    /// The big header has scrolled away, so the small one stands in at the top.
    @StateObject private var compact = Local(false)

    var body: some View {
        let items = model.items(person)
        let calls = person["calls"] as? [JSON] ?? []
        let liveNow = phone.liveCalls(for: person.str("who"), history: calls)
        ScrollViewReader { reader in
            ScrollView {
                VStack(spacing: 14) {
                    VStack(spacing: 6) {
                        Avatar(person: person, size: 88)
                        HStack(spacing: 6) {
                            Text(HubModel.name(person)).font(.title.bold()).textSelection(.enabled)
                            buttons(calls)
                        }
                        Text(HubModel.subtitle(person)).foregroundStyle(.secondary).textSelection(.enabled)
                    }
                    // WHERE THE BIG HEADER'S BOTTOM IS, so the small one shows once it has gone.
                    .background(GeometryReader { g in
                        let bottom = g.frame(in: .named("conversation")).maxY
                        Color.clear
                            .onAppear { setCompact(bottom < 0) }
                            .onChange(of: bottom) { setCompact($0 < 0) }
                    })
                    .padding(.top, 24).padding(.bottom, 6)
                    ForEach(items) { item in
                        Group {
                            if let c = item.call {
                                CallCard(model: model, call: c, player: model.player)
                            } else if let m = item.message { MessageRows(model: model, message: m) }
                        }
                        .id(item.id)
                    }
                    // A CALL NOT YET IN THE HISTORY shows here, with its captions as they come.
                    ForEach(liveNow, id: \.0) { id, c in
                        VStack(alignment: .leading, spacing: 10) {
                            HStack(spacing: 8) {
                                Label(c.ended ? "Call ended" : "On a call", systemImage: "phone.fill")
                                    .font(.subheadline.weight(.semibold)).foregroundStyle(c.ended ? Color.secondary : Color.green)
                            }
                        }
                        .padding(14)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .background(RoundedRectangle(cornerRadius: 12, style: .continuous)
                            .strokeBorder(Color.green.opacity(c.ended ? 0.2 : 0.5)))
                    }
                    if items.isEmpty && liveNow.isEmpty {
                        // JUST PICKED: the list line came first, and their calls are on the way.
                        if person["call_count"] != nil {
                            ProgressView().controlSize(.small)
                        } else {
                            Text("Nothing yet.").foregroundStyle(.secondary)
                        }
                    }
                    Color.clear.frame(height: 1).id("end")
                }
                .frame(maxWidth: 640)
                .padding(.horizontal, 24).padding(.bottom, 16)
                .frame(maxWidth: .infinity)
            }
            .coordinateSpace(name: "conversation")
            .overlay(alignment: .top) {
                if compact.value {
                    VStack(spacing: 0) {
                        HStack(spacing: 10) {
                            Avatar(person: person, size: 28)
                            VStack(alignment: .leading, spacing: 0) {
                                Text(HubModel.name(person)).font(.headline)
                                Text(HubModel.subtitle(person)).font(.caption).foregroundStyle(.secondary)
                            }
                            buttons(calls)
                            Spacer()
                        }
                        .padding(.horizontal, 16).padding(.vertical, 8)
                        Divider()
                    }
                    .background(.bar)
                    .transition(.opacity)
                }
            }
            .animation(.easeOut(duration: 0.15), value: compact.value)
            // THE LATEST AT THE BOTTOM, in view on opening and when something new arrives.
            .onAppear { if !scrollToFocus(reader, items) { reader.scrollTo("end", anchor: .bottom) } }
            .onChange(of: items.count) { _ in
                if !scrollToFocus(reader, items) {
                    withAnimation { reader.scrollTo("end", anchor: .bottom) }
                }
            }
            .onChange(of: person.str("who")) { _ in reader.scrollTo("end", anchor: .bottom) }
        }
        .sheet(isPresented: $editing.value) { RenameSheet(model: model) }
    }

    /// A search result opened this page: show that call, not the newest. True when it did.
    private func scrollToFocus(_ reader: ScrollViewProxy, _ items: [HubModel.Item]) -> Bool {
        return false
    }

    private func setCompact(_ on: Bool) {
        if compact.value != on { compact.value = on }
    }

    /// Rename, and Open in Contacts — beside the name, big or small.
    @ViewBuilder private func buttons(_ calls: [JSON]) -> some View {
        if !person.str("display").isEmpty || !calls.isEmpty || !(person["messages"] as? [JSON] ?? []).isEmpty {
            Button { editing.value = true } label: { Image(systemName: "pencil") }
                .buttonStyle(.borderless).foregroundStyle(.secondary).help("Rename")
        }
        // THE CARD THE NAME CAME FROM, opened in Contacts — the only app that edits it.
        // `addressbook://` takes a contact's identifier.
        let card = person.str("contact_id")
        if !card.isEmpty, let url = URL(string: "addressbook://" + card) {
            Button { NSWorkspace.shared.open(url) } label: { Image(systemName: "person.crop.square") }
                .buttonStyle(.borderless).foregroundStyle(.secondary).help("Open in Contacts")
        }
    }
}




// MARK: - a call


private struct CallCard: View {
    @ObservedObject var model: HubModel
    let call: JSON

    @ObservedObject var player: CallPlayer

    var body: some View {
        let mine = player.callID == call.str("call_id")
        VStack(alignment: .leading, spacing: 10) {
            HStack(spacing: 8) {
                if !call.str("audio").isEmpty {
                    Button { player.toggle(callID: call.str("call_id"), path: call.str("audio")) } label: {
                        Image(systemName: mine && player.playing ? "pause.circle.fill" : "play.circle.fill")
                            .font(.system(size: 20))
                    }
                    .buttonStyle(.borderless)
                    .help(player.blocked ? "Not during a call" : mine && player.playing ? "Pause" : "Play")
                }
                Text(HubModel.when(call.str("started").isEmpty ? call.str("at") : call.str("started")))
                    .font(.subheadline.weight(.semibold))
                Spacer()
                let at = player.place(of: call.str("call_id"))
                Text(mine || at > 0 ? "\(HubModel.clock(at)) / \(HubModel.clock(call.num("seconds")))"
                                    : HubModel.callMeta(call))
                    .font(.caption).monospacedDigit().foregroundStyle(.secondary)
            }
            if let problem = player.problem, problem.callID == call.str("call_id") {
                Text(problem.text).font(.caption).foregroundStyle(.orange)
            }
            // A RECORDING, NOT A TRANSCRIPT: the recorder has no speech engine, so a call says
            // only what happened to it — missed, nothing recorded — and otherwise plays.
            if let state = HubModel.callState(call) {
                Text(state).foregroundStyle(.secondary).italic()
            }
        }
        .padding(14)
        .background(RoundedRectangle(cornerRadius: 12, style: .continuous)
            .fill(Color(nsColor: .windowBackgroundColor).opacity(0.6)))
        // THIS CALL'S FILES WITH THE LOGS (2026-10-06): what a wrong transcript needs reproduced.
        .contextMenu {
            Button("Export for Support…") {
                (NSApp.delegate as? AppDelegate)?.exportLogsWith(call: call.str("call_id"))
            }
            Divider()
            // THE WHOLE CALL, NOT THE FILE (2026-10-07): deleting the recording in Finder leaves
            // the call in the list; this removes it everywhere the app keeps it (erase.py).
            Button("Delete Call…", role: .destructive) {
                let alert = NSAlert()
                alert.messageText = "Delete this call?"
                alert.informativeText = "This cannot be undone."
                alert.alertStyle = .warning
                alert.addButton(withTitle: "Delete")
                alert.addButton(withTitle: "Cancel")
                alert.buttons.first?.hasDestructiveAction = true
                if alert.runModal() == .alertFirstButtonReturn { model.deleteCall(call.str("call_id")) }
            }
        }
    }
}


// MARK: - a message

private struct MessageRows: View {
    @ObservedObject var model: HubModel
    let message: JSON

    var body: some View {
        VStack(spacing: 8) {
            if !message.str("them").isEmpty {
                Balloon(text: message.str("them"), mine: false,
                        caption: "\(message.str("network")) · \(HubModel.when(message.str("at")))")
            }
            if !message.str("us").isEmpty {
                // NOT DELIVERED is a different thing from sent, and the caption is where it shows.
                let caption = message.str("by") == "agent" ? "Answered by the agent"
                    : (message.bool("held") ? "Not delivered · " : "You · ") + HubModel.when(message.str("at"))
                Balloon(text: message.str("us"), mine: true, caption: caption, held: message.bool("held"))
            }
        }
    }
}

/// The other party on the left, the owner on the right — the layout of Messages.
private struct Balloon: View {
    let text: String
    let mine: Bool
    let caption: String
    var held = false

    var body: some View {
        VStack(alignment: mine ? .trailing : .leading, spacing: 3) {
            Text(text)
                // WRAP, NEVER CUT: in a scrolling list SwiftUI sometimes gave a balloon one line
                // and an ellipsis ("…meet u…", 2026-10-01). It may always grow taller.
                .fixedSize(horizontal: false, vertical: true)
                .textSelection(.enabled)
                .padding(.horizontal, 12).padding(.vertical, 7)
                .foregroundStyle(held ? Color.secondary : Color.primary)
                .background(RoundedRectangle(cornerRadius: 16, style: .continuous)
                    // ONE GREY FOR BOTH SIDES (Stanley, 2026-09-29): blue for yours drew the eye to
                    // the half you already know. Left and right say whose it is.
                    .fill(held ? Color.gray.opacity(0.15) : Color(nsColor: .quaternaryLabelColor)))
            if !caption.isEmpty {
                Text(caption).font(.caption2).foregroundStyle(.secondary)
            }
        }
        .frame(maxWidth: 460, alignment: mine ? .trailing : .leading)
        .frame(maxWidth: .infinity, alignment: mine ? .trailing : .leading)
    }
}


// MARK: - rename

/// The one thing about a person here the owner can change: the name.
/// Empty removes the typed name, so the Contacts name — or the number — shows again.
/// Rename — and, for someone Contacts has no card for, add them there under that name
/// (Stanley, 2026-09-30): one sheet, the cursor already in the name. Someone already in Contacts
/// is renamed in the hub only; their real card is edited in Contacts, through Open in Contacts.
private struct RenameSheet: View {
    @ObservedObject var model: HubModel
    @Environment(\.dismiss) private var dismiss
    @StateObject private var name = Local("")
    @StateObject private var busy = Local(false)
    @StateObject private var toContacts = Local(true)
    /// Off to start with: this changes the owner's real card, which may sync elsewhere.
    @StateObject private var intoContacts = Local(false)
    @FocusState private var focused: Bool

    /// The card this person's name came from, where the app can write to it.
    private var card: String {
        guard let p = model.person, p.str("name_from") == "contacts" || !p.str("contact_id").isEmpty,
              ContactsWatch.access() == "allowed" else { return "" }
        return p.str("contact_id")
    }

    /// A number Contacts has no card for.
    private var addable: Bool {
        guard let p = model.person else { return false }
        return p.str("contact_id").isEmpty && p.str("name_from") != "contacts"
            && HubModel.isNumber(p.str("who"))
    }

    var body: some View {
        VStack(spacing: 0) {
            Form {
                Section {
                    TextField("Name", text: $name.value, prompt: Text(""))
                        .focused($focused)
                    if let who = model.person?.str("who") {
                        LabeledContent("Number", value: who)
                    }
                    if addable {
                        Toggle("Add to Contacts", isOn: $toContacts.value)
                    } else if !card.isEmpty {
                        Toggle("Also change in Contacts", isOn: $intoContacts.value)
                    }
                }
            }
            .formStyle(.grouped)
            HStack {
                if busy.value { ProgressView().controlSize(.small) }
                Spacer()
                Button("Cancel") { dismiss() }.keyboardShortcut(.cancelAction)
                Button("Save") {
                    busy.value = true
                    let typed = name.value.trimmingCharacters(in: .whitespaces)
                    let who = model.person?.str("who") ?? ""
                    let add = addable && toContacts.value && !typed.isEmpty
                    let change = !card.isEmpty && intoContacts.value && !typed.isEmpty ? card : ""
                    Task {
                        await model.rename(typed)
                        if add { model.addContact(who, name: typed, edit: false) }
                        if !change.isEmpty, !ContactsAdd.rename(id: change, to: typed) {
                            model.notice = .init(ok: false, text: "Contacts did not take the new name.")
                        }
                        busy.value = false
                        dismiss()
                    }
                }
                .keyboardShortcut(.defaultAction)
                .disabled(busy.value)
            }
            .padding([.horizontal, .bottom], 20)
        }
        .frame(width: 420)
        .onAppear {
            name.value = model.person?.str("display") ?? ""
            focused = true
        }
    }
}

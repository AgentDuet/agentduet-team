import AVFoundation
import AppKit
import Foundation

/// The native hub's state (2026-09-29): who has called or written, and what each conversation
/// holds. Read from `/api/threads`, the route the HTML hub reads, so the two show the same people.
///
/// This is the READING half. Replying and the assistant come next, then the in-app phone — so
/// until then the native hub is a preview window beside the working one.
@MainActor final class HubModel: ObservableObject {

    /// One call or one message, in the order the conversation happened.
    struct Item: Identifiable {
        let id: String
        let at: String
        let call: JSON?
        let message: JSON?
    }

    static let home: String? = nil

    @Published private(set) var people: [JSON] = []
    @Published private(set) var panel: JSON = [:]
    @Published var picked: String? = HubModel.home
    /// AGENTDUET TEAM'S EMPLOYEES (2026-10-23): one per line — the number dialled, or dialling, on
    /// our side of the trunk — and the one open. Nil is the list of them; the people list then shows
    /// only that line's callers. Always empty and nil outside the team edition.
    @Published private(set) var lines: [JSON] = []
    @Published private(set) var line: String?
    /// Whether someone is on a call now, or one that has just ended — the phone's to say.
    var onLine: (String) -> Bool = { _ in false }
    /// A call's recording, played from its card.
    let player = CallPlayer()
    /// The last PERSON opened, so "her" and "this person" in a question resolve to them.
    private(set) var lastPerson = ""
    @Published var search = ""
    /// Settings, which the app opens — at a section, or where it was.
    var openSettings: ((String?) -> Void)?
    @Published var notice: SettingsModel.Notice?

    let api: DaemonAPI
    private var timer: Timer?

    init(api: DaemonAPI) { self.api = api }

    func start() {
        Task { await load() }
        timer?.invalidate()
        // Five seconds, as the HTML hub polls: a message arriving, a transcript landing.
        timer = Timer.scheduledTimer(withTimeInterval: 5, repeats: true) { [weak self] _ in
            Task { @MainActor in await self?.load() }
        }
    }

    /// Closing the window stops a recording that is playing, too.
    func stop() { timer?.invalidate(); timer = nil; player.stop() }

    func load() async {
        // ONE PERSON IN FULL: the one open. Everyone else comes back light — enough for the list
        // — so the poll does not grow with every call ever made (web.api_threads, `open`).
        var ask = ["open": picked ?? ""]
        if true, let line { ask["line"] = line }
        let query = ask
        async let t = api.get("/api/threads", query: query)
        async let p = api.get("/api/panel")
        let (threads, panel) = await (t, p)
        people = threads["people"] as? [JSON] ?? []
        lines = threads["lines"] as? [JSON] ?? []
        self.panel = panel
        // A CALLER ON THE LINE IS NOT YET IN THE LIST — a first-time caller is filed when the call
        // ends — so "not in the list" must not send the page back to the assistant while their
        // call is live or just ended (2026-10-01: in a demo it snapped back every five seconds).
        if !people.contains(where: { $0.str("who") == picked }),
           !(picked.map { onLine($0) } ?? false) {
            picked = Self.home
        }
        // THE RECORDER OPENS ON SOMEONE: it has no assistant page to stand on. Nor has AgentDuet
        // Team while its switch is off.
        if picked == nil { picked = people.first?.str("who") }
        markSeen()
    }

    // MARK: - the list

    var shown: [JSON] {
        let q = search.trimmingCharacters(in: .whitespaces).lowercased()
        guard !q.isEmpty else { return people }
        // A NUMBER AS PEOPLE TYPE IT — "202 555 0101" finds +12025550101 — so digits match digits.
        let digits = q.filter(\.isNumber)
        return people.filter {
            $0.str("who").lowercased().contains(q) || $0.str("display").lowercased().contains(q)
                || (digits.count >= 3 && $0.str("who").filter(\.isNumber).contains(digits))
        }
    }

    var person: JSON? { people.first { $0.str("who") == picked } }

    static func name(_ p: JSON) -> String {
        p.str("display").isEmpty ? p.str("who") : p.str("display")
    }

    static func initials(_ p: JSON) -> String {
        guard !p.str("display").isEmpty else { return "" }
        return p.str("display").split(separator: " ").prefix(2).compactMap { $0.first }
            .map(String.init).joined().uppercased()
    }

    static func counts(_ p: JSON) -> String {
        // A LIST LINE carries its count (`call_count`): only the open person's calls are sent.
        let c = p["call_count"] != nil ? Int(p.num("call_count")) : (p["calls"] as? [JSON] ?? []).count
        let m = (p["messages"] as? [JSON] ?? []).count
        var bits: [String] = []
        if c > 0 { bits.append("\(c) call\(c == 1 ? "" : "s")") }
        if m > 0 { bits.append("\(m) message\(m == 1 ? "" : "s")") }
        return bits.isEmpty ? "No activity" : bits.joined(separator: " · ")
    }

    /// The number stays in sight under a name, so the owner can always check who it really is.
    static func subtitle(_ p: JSON) -> String {
        var bits: [String] = []
        let who = p.str("who")
        if !p.str("display").isEmpty, who.range(of: #"^\+?\d{6,15}$"#, options: .regularExpression) != nil {
            bits.append(who)
        }
        bits.append(counts(p))
        return bits.joined(separator: " · ")
    }

    // MARK: - the conversation

    /// INTERLEAVED BY TIME, since a person who rang and then wrote is one conversation. A call is
    /// placed by when it BEGAN, not when it was filed.
    func items(_ p: JSON) -> [Item] {
        let calls = (p["calls"] as? [JSON] ?? []).enumerated().map { i, c in
            Item(id: "c\(i)-\(c.str("call_id"))", at: c.str("started").isEmpty ? c.str("at") : c.str("started"),
                 call: c, message: nil)
        }
        let msgs = (p["messages"] as? [JSON] ?? []).enumerated().map { i, m in
            Item(id: "m\(i)-\(m.str("at"))", at: m.str("at"), call: nil, message: m)
        }
        return (calls + msgs).sorted { $0.at < $1.at }
    }

    static func callState(_ c: JSON) -> String? {
        if c.bool("norecording") && c.bool("missed") { return c.bool("outgoing") ? "No answer." : "Missed call." }
        if c.bool("norecording") { return "No recording." }
        if c.bool("silent") { return "No audio." }
        return nil
    }

    /// What kind of call, and how long. Files and bytes are the recorder's business, not the
    /// owner's.
    static func callMeta(_ c: JSON) -> String {
        let kind = "Voice call"
        return c.num("seconds") > 0 ? "\(kind) · \(clock(c.num("seconds")))" : kind
    }

    static func clock(_ seconds: Double) -> String {
        let s = Int(seconds.rounded())
        return String(format: "%d:%02d", s / 60, s % 60)
    }

    // MARK: - the connection

    /// The number this install is reached on: yours where set, else the line.
    var myNumber: String { panel.str("phone").isEmpty ? panel.str("line") : panel.str("phone") }
    var connected: Bool { ["live", "connecting", "retrying"].contains(panel.str("channel")) }
    /// NOT SIGNED IN IS NOT "NOT CONNECTED": with no credential the fix is to sign in.
    var connection: String {
        if connected { return "Connected" }
        return panel.str("channel") == "unset" ? "Not Signed In" : "Not Connected"
    }

    // MARK: - the toolbar

    private var here: JSON { panel.obj("answer_here") }
    /// Only in carry mode, where there is a call to pass through.
    var carry: Bool { here.bool("carry") }
    var answerHere: Bool { here.bool("on") }
    /// The shell's own answer (MicWatch); "unknown" is treated as usable, as the daemon does.
    var micOK: Bool { ["ok", "unknown", ""].contains(here.str("mic")) }
    var micReason: String {
        switch here.str("mic") {
        case "lid": return "The lid is closed."
        case "none": return "No microphone found."
        case "blocked": return "Microphone access is off."
        case "silent": return "The microphone is silent."
        default: return "The microphone is ready."
        }
    }

    /// The owner's intent, saved as set; whether they can be heard is the light beside it.
    func setAnswerHere(_ on: Bool) {
        guard !Quarantine.answerHere else { return }
        // ASKED NOW, not over a ringing call: macOS asks for the microphone the first time, and
        // that prompt belongs to the moment the owner opted in.
        if on, AVCaptureDevice.authorizationStatus(for: .audio) == .notDetermined {
            AVCaptureDevice.requestAccess(for: .audio) { _ in
                Task { @MainActor in AppDelegate.comeBack() }   // the prompt took the focus away
            }
        }
        Task {
            _ = await api.post("/api/setup/setting", ["field": "answer_here", "value": on ? "yes" : "no"])
            await load()
        }
    }

    // MARK: - actions

    /// ON SCREEN IS SEEN: up to the newest item this window has.
    private func markSeen() {
        guard let p = person, p.num("unread") > 0 else { return }
        // BY THE TIME THE DAEMON COUNTS WITH: a call's `at`, when it was filed at hang-up — not
        // `started`, which orders the page. Sent as `started`, the newest call was always later
        // than "seen" and its badge could not be cleared (reported 2026-09-30).
        let calls = (p["calls"] as? [JSON] ?? []).map { $0.str("at") }
        let msgs = (p["messages"] as? [JSON] ?? []).map { $0.str("at") }
        let newest = (calls + msgs).max() ?? ""
        Task { _ = await api.post("/api/seen", ["who": p.str("who"), "at": newest]) }
    }

    /// Open one employee's calls, or the list of employees (nil). Their newest caller is not
    /// opened for them: the page stays where it was until someone is chosen.
    func pickLine(_ l: String?) {
        guard l != line else { return }
        line = l
        search = ""
        picked = Self.home
        Task { await load() }
    }

    /// An employee as shown: their name from Contacts, else the number, else what it is.
    static func lineName(_ l: JSON) -> String {
        if !l.str("display").isEmpty { return l.str("display") }
        return l.str("line").isEmpty ? "Unknown line" : l.str("line")
    }

    func pick(_ who: String?) {
        let changed = who != picked
        picked = who
        // THEIR CALLS IN FULL NOW, not at the next poll: until then the page has only the list's
        // light entries for them.
        if changed { Task { await load() } }
        if let who { lastPerson = who }
        notice = nil
        markSeen()
    }




    /// A phone number, as the daemon's identities are: an optional "+" and six or more digits.
    static func isNumber(_ who: String) -> Bool {
        let digits = who.hasPrefix("+") ? String(who.dropFirst()) : who
        return digits.count >= 6 && digits.allSatisfy(\.isNumber)
    }

    /// A new contact for this number, opened in Contacts' editor — or, without Contacts access,
    /// a card Contacts asks to add. Only a failure is worth saying: what opens is the outcome.
    func addContact(_ who: String, name: String = "", edit: Bool = true) {
        if ContactsAdd.addAndEdit(number: who, name: name, edit: edit) { return }
        Task {
            let r = await api.post("/api/contacts/add", ["who": who])
            if r["ok"] as? Bool == false { notice = .init(ok: false, text: r.str("message")) }
        }
    }


    /// Edit's Save. Empty removes the typed name, so the Contacts name or the number shows again.
    func rename(_ name: String) async {
        guard let who = picked else { return }
        _ = await api.post("/api/name", ["who": who, "name": name])
        await load()
    }

    /// A call's Delete Call…: its recording, transcript and record (erase.py).
    func deleteCall(_ id: String) {
        if player.callID == id { player.stop() }
        Task {
            let r = await api.post("/api/calls/delete", ["call": id])
            if r["ok"] as? Bool != true {
                notice = .init(ok: false, text: r.str("message").isEmpty ? "The call was not deleted."
                                                                         : r.str("message"))
            }
            await load()
        }
    }


    // MARK: - dates

    /// "29 Sep, 18:41", from the daemon's local ISO times ("2026-09-29T18:41:12", with or without
    /// fractional seconds, or with a space for the T).
    static func when(_ iso: String) -> String {
        guard iso.count >= 19 else { return iso }
        let f = DateFormatter()
        f.locale = Locale(identifier: "en_US_POSIX")
        f.dateFormat = "yyyy-MM-dd'T'HH:mm:ss"
        let head = String(iso.prefix(19)).replacingOccurrences(of: " ", with: "T")
        guard let d = f.date(from: head) else { return iso }
        return d.formatted(.dateTime.day().month(.abbreviated).hour().minute())
    }
}

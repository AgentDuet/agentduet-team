import AppKit
import Combine
import Foundation

/// The native setup window's steps and actions (2026-09-29) — the HTML wizard's behaviour, drawn
/// with macOS's own controls.
///
/// The daemon's state, the permissions and their actions come from a `SettingsModel`, so setup
/// and Settings read one source and ask for a permission the same way. What is setup's own is the
/// order of the steps and what finishing means.
@MainActor final class SetupModel: ObservableObject {

    enum Step { case terms, signIn, permissions, quick }

    @Published var step: Step = .terms
    /// The Terms of Use and Privacy Policy as the daemon serves them (legal.py), and the version
    /// an Agree is to.
    @Published var terms: JSON = [:]
    @Published var notice: SettingsModel.Notice?
    @Published var name = ""
    @Published var atLogin = true
    @Published var onAir = false
    @Published var finishing = false

    let settings: SettingsModel
    /// The first step — shared with Settings' Sign In… sheet.
    let signIn: SignInModel
    /// A walk through again (from Settings, or on an instance already set up): Finish only goes
    /// back, and there is Cancel rather than Quit.
    private(set) var rerun: Bool
    var onFinish: (() -> Void)?
    var onQuit: (() -> Void)?

    private var nameWas = ""

    /// The settings model's changes, passed on as this one's.
    private var relay: AnyCancellable?

    init(api: DaemonAPI, rerun: Bool) {
        settings = SettingsModel(api: api)
        signIn = SignInModel(settings: settings)
        self.rerun = rerun
        signIn.onDone = { [weak self] in self?.step = .permissions }
        // THE STEPS READ `settings`, BUT THE WINDOW WATCHES THIS MODEL. Without passing its changes
        // on, a permission granted in the background was never drawn: Allow stayed "Allow" while
        // the daemon said granted (2026-10-03, and the report from Samip before it).
        relay = settings.objectWillChange.sink { [weak self] _ in self?.objectWillChange.send() }
    }

    private var api: DaemonAPI { settings.api }

    func start() async {
        settings.start()
        await settings.load()
        let cur = settings.cur
        rerun = rerun || cur.bool("setup_done")
        nameWas = cur.str("name")
        name = cur.str("name").isEmpty ? cur.str("os_name") : cur.str("name")
        signIn.prefill()
        // THE TERMS COME FIRST, before sign-in, which is already a use of the service — and only
        // until they are agreed to, so a walk through again does not ask twice.
        terms = await api.get("/api/terms")
        step = terms.bool("agreed") ? afterTerms : .terms
        let state = await api.get("/api/state")
        onAir = ["live", "connecting", "retrying"].contains(state.obj("channel").str("channel"))
    }

    func stop() { settings.stop() }

    // MARK: - sign in

    /// SIGNED IN ALREADY, the first step has nothing left to ask. AGENTDUET AI has no line, so
    /// it has no sign-in step at all.
    private var afterTerms: Step { settings.signedIn || !Edition.calls ? .permissions : .signIn }

    // MARK: - terms

    func agree() {
        Task {
            let r = await api.post("/api/terms", ["version": terms.str("version")])
            if r.bool("ok") { notice = nil; step = afterTerms; return }
            // THE TERMS CHANGED while they were on screen: show the new ones, never agree to them.
            notice = .init(ok: false, text: r.str("message"))
            terms = await api.get("/api/terms")
        }
    }

    // MARK: - sign in

    func skipSignIn() { signIn.notice = nil; step = .permissions }

    // MARK: - permissions

    var documentsAllowed: Bool { settings.documentsState == "allowed" }


    // MARK: - quick setup


    func finish() {
        finishing = true
        Task {
            defer { finishing = false }
            // THE NAME IS QUICK SETUP'S, which the recorder does not show — so it saves none.
            // A RE-RUN JUST GOES BACK. Handover is the installer's last act; on an instance
            // already set up it would be a daemon restart for no reason.
            if rerun { onFinish?(); return }
            // BEFORE HANDOVER, which may stand this daemon down for the installed copy.
            _ = await api.post("/api/setup/login-item", ["want": atLogin])
            let r = await api.post("/api/handover")
            if r.bool("ok") { onFinish?() } else { notice = .init(ok: false, text: r.str("message")) }
        }
    }

    /// Quit, from a first run: stop the daemon. What was saved stays saved.
    func quit() {
        Task {
            _ = await api.post("/api/quit")
            onQuit?()
        }
    }
}

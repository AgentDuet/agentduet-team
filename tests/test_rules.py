"""Team regression rules. Run with .venv-build/bin/python tests/test_rules.py.

AI/ASR tests were removed with their implementations. These retain the call recording,
identity, authentication, permissions, lifecycle and packaging regressions from Desktop.
All state is isolated before importing the app.
"""
import json
import os
import pathlib
import re
import shutil
import sys
import tempfile
from datetime import datetime, timedelta

TMP = pathlib.Path(tempfile.mkdtemp(prefix="team-rules-"))
os.environ["AGENTDUET_HOME"] = str(TMP / "instance")
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "src"))
from agentduet_desktop import paths
PASS = FAIL = 0
FAILED = []

def _site_src(pkg):
    return (pathlib.Path(pkg) / "web.py").read_text(encoding="utf-8")

def ok(name: str, cond: bool, detail: str = "") -> None:
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  PASS  {name}")
    else:
        FAIL += 1
        FAILED.append(name)
        print(f"  FAIL  {name}" + (f"\n        {detail}" if detail else ""))

def eq(name: str, got, want) -> None:
    ok(name, got == want, f"got {got!r}, wanted {want!r}")

def test_no_undefined_names() -> None:
    """Every name the package uses is bound. Caught by pyflakes, not by import.

    WHY THIS EARNS ITS PLACE

    A scripted edit deleted `model = QwenVoice(...)` out of the voice call path while replacing
    the block around it. The file still parsed, every module still imported, and all 140 checks
    still passed — because nothing here opens a call. It would have failed with NameError on the
    first real caller, and it survived four commits.

    The same class of accident happened twice in one day. A linter is the systemic answer; a
    test that only exercises what it remembers to exercise is not.
    """
    print("\n  -- lint: no undefined names --")
    import subprocess
    src = pathlib.Path(__file__).parent.parent / "src" / "agentduet_desktop"
    try:
        done = subprocess.run([sys.executable, "-m", "pyflakes", *sorted(map(str, src.glob("*.py")))],
                              capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.SubprocessError) as exc:
        ok("pyflakes is available", False, f"{exc} — pip install pyflakes")
        return
    if done.returncode not in (0, 1):
        ok("pyflakes ran", False, done.stderr[:200])
        return
    # Only the fatal class. Unused imports and f-string nits are style, and failing the suite on
    # them would train people to ignore it.
    fatal = [l for l in done.stdout.splitlines()
             if "undefined name" in l or "referenced before assignment" in l]
    ok("no undefined names anywhere in the package", not fatal, "\n        ".join(fatal))

def test_daemon_identity() -> None:
    """The pid in the pid file is only OURS if we can recognise the process — including the
    macOS bundle, whose path contains a space."""
    print("\n  -- daemon identity: a bundle path has a space in it --")
    import subprocess as _sp
    from agentduet_desktop import service

    class _Out:
        def __init__(self, text): self.stdout = text

    def _fake_ps(answers):
        """Stand in for `ps`, answering per requested format."""
        def run(cmd, **kw):
            fmt = cmd[2]                      # "comm=" or "command="
            return _Out(answers.get(fmt, ""))
        return run

    real_run = service.subprocess.run
    # THE REGRESSION. The shipping macOS launch is the bundle, and "AgentDuet Desktop.app"
    # contains a space: splitting `command=` on whitespace basenames to "AgentDuet" and matches
    # nothing, so the daemon a Mac owner is actually running looked like somebody else's process.
    bundle = ("/Applications/AgentDuet Desktop.app/Contents/MacOS/agentduet-desktop")
    try:
        service.subprocess.run = _fake_ps({"comm=": bundle, "command=": bundle})
        ok("the macOS bundle daemon is recognised as ours", service._is_ours(4242))

        # From source, the executable is python and only the arguments name the module.
        service.subprocess.run = _fake_ps(
            {"comm=": "/usr/bin/python3.12",
             "command=": "/usr/bin/python3.12 -m agentduet_desktop.cli run"})
        ok("a from-source daemon is still recognised", service._is_ours(4242))

        # And the check must stay tight in the way it claims: a process that merely has the
        # project PATH in its arguments is not the daemon. (An argument that is exactly the
        # module name still matches, deliberately — that is what `-m agentduet_desktop.cli`
        # looks like, and the pid would also have to be in the pid file to matter.)
        service.subprocess.run = _fake_ps(
            {"comm=": "/bin/bash",
             "command=": "/bin/bash -c ls /Users/me/projects/agentduet-desktop/src"})
        ok("a shell sitting in the source tree is not ours", not service._is_ours(4242))
    finally:
        service.subprocess.run = real_run



def test_a_declined_window_declines_the_browser() -> None:
    """`--no-window` meant no frame and said nothing about a tab, so throwaways seized one."""
    print("\n  -- no window means no browser --")
    cli = (pathlib.Path(__file__).parent.parent / "src" / "agentduet_desktop"
           / "cli.py").read_text()
    shell = (pathlib.Path(__file__).parent.parent / "src" / "agentduet_desktop"
             / "shell.py").read_text()
    ok("the flag is passed through", "no_browser=args.no_window or args.headless" in cli)
    ok("and honoured at the first-run open", "first_run and not no_browser" in shell)
    # A fresh $AGENTDUET_HOME is a first run BY DEFINITION, which is why every throwaway
    # instance opened a tab — the condition was right and the flag simply did not reach it.
    ok("the url is still printed either way", 'print(f"  owner view: {url}")' in shell)

def test_one_pair_of_credential_files() -> None:
    """Dev-from-source and the installed app read the same two files, so they differ in less."""
    print("\n  -- one credential pair for both surfaces --")
    from agentduet_desktop import connector

    ok("the SDK's own key file is the key source", str(connector.KEY_FILE).endswith("/.agentduet"))
    ok("and the uuid sits beside it", str(connector.UUID_FILE).endswith("/.connector"))
    # NEITHER IS INSIDE $AGENTDUET_HOME, deliberately: wiping the instance to simulate a fresh
    # install must not wipe the credential, or every reset needs the platform team.
    from agentduet_desktop import paths
    for f in (connector.KEY_FILE, connector.UUID_FILE):
        ok(f"{f.name} survives wiping the instance", not str(f).startswith(str(paths.HOME)))
    # PREFILL WITHOUT THE SECRET: the uuid is an identifier, the key stays on disk.
    src = (pathlib.Path(__file__).parent.parent / "src" / "agentduet_desktop"
           / "connector.py").read_text()
    # It reported the literal "yes" until 2026-09-08, which the page rendered as a placeholder
    # beside an empty required box — so a stored key looked missing. It now reports a MASK. The
    # property this guards is unchanged and is the one that matters: never the key itself.
    ok("offered_pair reports a mask, never the key", "return _from_file(UUID_FILE), key_mask()" in src)
    ok("and the mask is bullets plus a short tail", '"•" * 8 + key[-KEY_MASK_CHARS:]' in src)
    ok("the whole key never appears in what is offered",
       "return key" not in src.split("def key_mask")[1].split("def offered_pair")[0])
    web = _site_src(pathlib.Path(__file__).parent.parent / "src" / "agentduet_desktop")
    ok("and a blank field falls back to the file", "connector.fill_from_files(key, uuid)" in web)
    submitted = connector.fill_from_files("typed", "typed-uuid")
    eq("anything typed still wins", submitted, ("typed", "typed-uuid"))

def test_the_line_is_a_number() -> None:
    """The header's line must be a number to ring, not whatever a channel called a subscriber."""
    print("\n  -- the line badge shows a NUMBER --")
    import json as _json
    import tempfile as _tempfile
    from agentduet_desktop import status

    # E.164 CAPS AT 15 DIGITS, and the absence of that bound is the whole bug: the pattern was
    # written to reject a uuid (it does) and a long numeric identifier walked past it. After the
    # first real WhatsApp message the header offered `1000000000000001` — a Meta
    # `phone_number_id`, sixteen digits — as the Example Mobile Line.
    for value, want in [("1000000000000001", False),          # WhatsApp phone_number_id
                        ("00000000-0000-4000-8000-000000000001", False),   # a DDUET connector
                        ("123456", False),                     # too short for any DID
                        ("+12025550106", True), ("12025550106", True),
                        ("+1 202 555 0106", True), ("+1 (555) 010-9999", True)]:
        eq(f"{value!r:40} is a number", status._looks_like_a_number(value), want)

    # AND THE RECOVERY PATH GOES THROUGH THE CHECK. It assigned _state["number"] directly while
    # the docstring claimed the shape check kept bad values out — so the one path that needed
    # the check was the one that skipped it.
    tmp = pathlib.Path(_tempfile.mkdtemp())
    status.NUMBER_FILE = tmp / "channel-number"
    sessions = tmp / "sessions.json"
    sessions.write_text(_json.dumps(
        {"wa": {"subscriber": "1000000000000001", "last_seen": "2026-09-07"}}))
    status._state["number"] = ""
    status.load_number(sessions)
    eq("a WhatsApp subscriber alone leaves the line unknown", status._state["number"], "")
    # An older row holding a real DID is still recovered — one unusable subscriber does not mean
    # no call ever happened.
    sessions.write_text(_json.dumps(
        {"wa": {"subscriber": "1000000000000001", "last_seen": "2026-09-07"},
         "call": {"subscriber": "+12025550106", "last_seen": "2026-09-06"}}))
    status._state["number"] = ""
    status.load_number(sessions)
    eq("but a real DID in an older row is", status._state["number"], "+12025550106")

def test_sign_in_uses_the_owners_own_browser() -> None:
    """In the app's own window, consent belongs in the system browser."""
    print("\n  -- sign-in opens a real browser --")
    from agentduet_desktop import oauth

    src = pathlib.Path(__file__).parent.parent / "src" / "agentduet_desktop"
    web = _site_src(src)
    oa = (src / "oauth.py").read_text()

    # WHY. `location.href` navigates whatever shows the page, and in the native window that is
    # an embedded webview with its own cookie jar — the owner's existing Google session counts
    # for nothing. Google also blocks OAuth in embedded views, and RFC 8252 says to use the
    # system browser for exactly this flow. Reported 2026-09-10.
    ok("there is a system-browser entry point", callable(oauth.open_consent))
    ok("it says why, citing the spec", "RFC 8252" in oa)
    ok("and it opens a browser rather than redirecting", "webbrowser.open(url" in oa)
    ok("the route exists", '"/api/connector/signin/open"' in web)
    ok("and launches off the loop", "asyncio.to_thread(oauth.open_consent" in web)
    # THE URL COMES BACK EVEN WHEN NOTHING OPENED, so a page can offer it to paste — the same
    # fallback the console flow prints.
    ok("the url is returned either way", '"url": url}' in web)

    native = pathlib.Path(__file__).resolve().parent.parent / "macos/Sources/AgentDuetShell/SignIn.swift"
    ok("native sign-in uses the browser API", "/api/connector/signin/open" in native.read_text())


def test_a_daemon_does_not_mistake_itself_for_a_predecessor() -> None:
    """A pid file survives a reboot; login hands out pids in nearly the same order every time."""
    print("\n  -- the daemon is not its own predecessor --")
    import os
    import unittest.mock as mock
    from agentduet_desktop import service

    pidfile = TMP / "self-pid" / "secretary.pid"
    pidfile.parent.mkdir(parents=True, exist_ok=True)

    with mock.patch.object(service, "PIDFILE", pidfile):
        # THE BUG: `SMAppService` auto-launches the app seconds into a boot, the daemon it spawns
        # is handed a pid near the one the previous boot's daemon left in the file, and sooner or
        # later it is the SAME one. The daemon then finds a live process named agentduet-desktop
        # (itself), reports "already running" and exits 0 — before logging is configured, so
        # nothing is written anywhere. Observed 2026-09-20, booted 21:23:55, app up 21:24:22,
        # file held 816, new daemon WAS 816.
        pidfile.write_text(str(os.getpid()))
        eq("a pid file naming us is stale, not a running daemon", service.running_pid(), None)

        # AND THE GUARD IT SITS BESIDE STILL WORKS — this must not become "ignore the pid file".
        pidfile.write_text(str(os.getpid() + 1))
        with mock.patch.object(service, "_alive", return_value=True), \
             mock.patch.object(service, "_is_ours", return_value=True):
            eq("another live daemon is still reported", service.running_pid(), os.getpid() + 1)
        with mock.patch.object(service, "_alive", return_value=True), \
             mock.patch.object(service, "_is_ours", return_value=False):
            eq("a recycled pid owned by something else is still refused",
               service.running_pid(), None)

    # THE SHELL MUST BE ABLE TO SAY WHY. The exit above prints its reason on stdout and never
    # reaches daemon.log, so discarding that output left the dialog tailing the PREVIOUS
    # session — healthy 200s under the words "did not start", which is what a tester was shown.
    swift = (pathlib.Path(__file__).parent.parent / "macos" / "Sources" / "AgentDuetShell"
             / "Daemon.swift").read_text()
    ok("the daemon's own output is kept, not sent to /dev/null",
       "p.standardOutput = captured" in swift and "p.standardError = captured" in swift)
    ok("nullDevice is no longer wired to either stream",
       "standardOutput = FileHandle.nullDevice" not in swift)
    ok("it is truncated per run, so the reason is never a stale one",
       "createFile(atPath: startLog.path" in swift)
    ok("the failure quotes what the daemon printed", "What it printed:" in swift)
    ok("and says the exit status", "It exited after" in swift and "terminationStatus" in swift)
    # THE PART THAT MADE THE DIALOG MISLEADING rather than merely unhelpful.
    ok("an unchanged daemon.log is labelled as an earlier session",
       "logSize() > logWasAt" in swift and "does not explain this" in swift)

def test_signing_survives_apples_timestamp_service() -> None:
    """A red build caused by nothing in the tree is still a red build."""
    print("\n  -- codesign retries the timestamp, and only the timestamp --")
    root = pathlib.Path(__file__).parent.parent
    wrapper = root / "packaging" / "codesign-retry.sh"

    ok("the wrapper exists", wrapper.is_file())
    ok("and is executable — xargs runs it directly", os.access(wrapper, os.X_OK))
    body = wrapper.read_text()
    ok("it retries", "CODESIGN_ATTEMPTS" in body and "sleep" in body)
    # THE PART THAT MAKES IT SAFE. Retrying a missing identity five times just buries the real
    # message under four repeats and costs a minute before saying the same thing.
    ok("but only when the timestamp service is what failed", 'grep -qi "timestamp"' in body)

    # BOTH PATHS, or they drift — the local script and CI signed independently before this.
    for f in (".github/workflows/build.yml", "packaging/sign-macos.sh"):
        text = (root / f).read_text()
        bare = [l for l in text.splitlines()
                if "codesign " in l and "--timestamp" in l and "codesign-retry" not in l]
        ok(f"{f} signs nothing with a bare timestamped codesign", not bare, str(bare[:1]))
        ok(f"{f} goes through the wrapper", "codesign-retry.sh" in text)

def test_signing_out_closes_a_live_channel() -> None:
    """2026-09-29: a channel signed out of stayed live, and calls kept arriving."""
    print("\n  -- signing out closes the channel --")
    import asyncio
    import unittest.mock as mock
    from agentduet_desktop import secretary_agent as sa

    class _SM:
        def __init__(self): self.closed = False
        async def disconnect(self): self.closed = True

    ready = {"v": True}
    sm = _SM()
    async def go():
        with mock.patch.object(sa, "CONNECTOR_POLL_SECONDS", 0.01), \
             mock.patch.object(sa, "connector_ready", lambda: ready["v"]):
            task = asyncio.create_task(sa._close_when_signed_out(sm))
            await asyncio.sleep(0.05)
            still = not sm.closed
            ready["v"] = False                     # the owner signs out
            await asyncio.wait_for(task, 1)
            return still
    still_open = asyncio.run(go())
    ok("a channel with a credential stays open", still_open)
    ok("and is closed once the credential is gone", sm.closed)
    src = (pathlib.Path(sa.__file__)).read_text()
    ok("the channel is watched while it runs",
       "watch = asyncio.create_task(_close_when_signed_out(sm))" in src)
    ok("and a signed-out daemon waits for a credential rather than retrying without one",
       "# SIGNED OUT SINCE THE LAST CONNECT" in src)

def test_documents_permission() -> None:
    """Recordings move to ~/Documents/AgentDuet only on a Mac that asked and was granted."""
    print("\n  -- the Documents folder: asked for, kept out of iCloud --")
    import unittest.mock as _m
    from agentduet_desktop import macperms, paths as _p
    tmp = pathlib.Path(tempfile.mkdtemp())
    try:
        home, run = tmp / "home", tmp / "run"
        (home / "Documents").mkdir(parents=True)
        legacy = run / "recordings"
        with _m.patch.object(pathlib.Path, "home", return_value=home), \
             _m.patch.object(_p, "RUN", run), \
             _m.patch.object(macperms, "applies", return_value=True):
            macperms._marked.clear()
            # NEVER TOUCHED UNASKED: the first access is the one macOS prompts for.
            eq("not asked yet", macperms.documents_state(), "not-asked")
            ok("and nothing was created", not (home / "Documents" / "AgentDuet").exists())
            ok("an install that never asked keeps its folder",
               macperms.recordings_default(legacy) is None)
            macperms._write("documents", "granted")
            eq("granted, a new install records in Documents",
               macperms.recordings_default(legacy), home / "Documents" / "AgentDuet")
            legacy.mkdir(parents=True)
            (legacy / "old.wav").write_bytes(b"")
            ok("but an install with recordings already keeps them together",
               macperms.recordings_default(legacy) is None)
        if sys.platform == "darwin":
            f = tmp / "marked"
            f.mkdir()
            ok("the iCloud mark is set", macperms.mark_local(f))
            out = __import__("subprocess").run(["xattr", "-p", macperms.IGNORE_XATTR, str(f)],
                                               capture_output=True, text=True).stdout.strip()
            eq("and reads back", out, "1")
            # SYNC TO iCLOUD: off marks whatever folder is in use, on removes the mark.
            from agentduet_desktop import owner as _ow
            g = tmp / "chosen"
            g.mkdir()
            def mark():
                return __import__("subprocess").run(["xattr", "-p", macperms.IGNORE_XATTR, str(g)],
                                                    capture_output=True, text=True).stdout.strip()
            macperms.forget_choice()
            with _m.patch.object(_ow, "sync_icloud", return_value=False):
                macperms.sync_choice(g)
            eq("off by default, a chosen folder is marked too", mark(), "1")
            with _m.patch.object(_ow, "sync_icloud", return_value=True):
                macperms.sync_choice(g)
            eq("on: the next lookup removes the mark", mark(), "")
            __import__("subprocess").run(["xattr", "-w", macperms.IGNORE_XATTR, "1", str(g)])
            with _m.patch.object(_ow, "sync_icloud", return_value=True):
                macperms.sync_choice(g)
                eq("applied once per process: a mark put back stays", mark(), "1")
                macperms.forget_choice()
                macperms.sync_choice(g)
            eq("until the setting is saved again", mark(), "")
            ok("unmarking an unmarked folder is not a failure", macperms.unmark(g))
            ok("a temp folder is not in iCloud", not macperms.in_icloud(g))
            for raw, want in (("", False), ("yes", True), ("on", True), ("yse", False), ("no", False)):
                with _m.patch.object(_ow, "_sections", return_value={"Sync to iCloud": raw}):
                    eq(f"## Sync to iCloud {raw!r}", _ow.sync_icloud(), want)
            macperms.forget_choice()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    src = pathlib.Path(__file__).parent.parent / "src" / "agentduet_desktop"
    plist = (pathlib.Path(__file__).parent.parent / "packaging" / "make-macos-app.sh").read_text()
    ok("macOS is told why", "NSDocumentsFolderUsageDescription" in plist)

def test_logs_can_be_exported() -> None:
    """Help › Export Logs…: one zip a tester can send, with no credential in it."""
    print("\n  -- export logs: what goes in, and what never does --")
    import io
    import unittest.mock as mock
    import zipfile
    from agentduet_desktop import logbundle, paths
    run = TMP / "logs-run"
    run.mkdir(parents=True, exist_ok=True)
    (run / "daemon.log").write_text(
        'GET /api/panel?t=Cm6ShSlph7nVJaPNwbAlbA HTTP/1.1\n'
        'connect with api_key=sk-live-123 and Authorization: Bearer eyJhbGciOi.x.y\n'
        '{"refresh_token": "rt-abc"} call from +12025550102\n')
    (run / "permissions.json").write_text('{"documents": "granted"}')
    (run / "contacts.json").write_text('{"access": "allowed", "read": 3, "names": {"+1": "Mira"}}')
    (run / "owner_chat.json").write_text('{"secret": "chat"}')
    (TMP / ".env").write_text("AGENTDUET_API_KEY=sk-live-123")
    with mock.patch.object(paths, "RUN", run):
        z = zipfile.ZipFile(io.BytesIO(logbundle.bundle()))
    names = z.namelist()
    log = z.read("daemon.log").decode()
    ok("the site token is scrubbed from every request line", "Cm6ShSlph7nVJaPNwbAlbA" not in log
       and "t=REDACTED" in log, log)
    ok("and anything else shaped like a secret", "sk-live-123" not in log and "eyJhbGciOi" not in log
       and "rt-abc" not in log, log)
    ok("the numbers stay — they are what a diagnosis needs", "+12025550102" in log)
    ok("the chat, the credentials and the recordings never go in",
       not any(n in names for n in ("owner_chat.json", ".env", "oauth.json")))
    access = z.read("contacts-access.json").decode()
    ok("Contacts: whether access was given, never the names", "allowed" in access and "Mira" not in access)
    ok("it says which build it came from", "about.json" in names and "README.txt" in names)
    root = pathlib.Path(__file__).parent.parent
    app = (root / "macos/Sources/AgentDuetShell/AppDelegate.swift").read_text()
    ok("the Help menu offers it", '"Export Logs…", action: #selector(exportLogs)' in app)
    ok("and says what is in it before it is saved", "include phone numbers and caller names" in app)
    ok("About offers it too", 'Button("Export Logs…")' in
       (root / "macos/Sources/AgentDuetShell/SettingsView.swift").read_text())
    ok("the route is served", 'web.get("/api/logs", api_logs)' in _site_src(root / "src/agentduet_desktop"))

def test_calls_index() -> None:
    """The call log's SQLite index: every reader sees every call, and the file stays the record."""
    print("\n  -- the call log, indexed --")
    import json as _json
    import unittest.mock as _m
    from agentduet_desktop import calls as _c
    d = pathlib.Path(tempfile.mkdtemp())
    log, db = d / "calls.jsonl", d / "calls.db"
    with _m.patch.object(_c, "LOG", log), _m.patch.object(_c, "DB", db), \
         _m.patch.object(_c.paths, "RUN", d):
        _c.record("c1", "+12025550103", "carried", recordings=["a.wav"], outgoing=True)
        eq("a call is in the file and the index", (log.read_text().count("\n"), _c.get("c1")["caller"]),
           (1, "+12025550103"))
        # AN OLDER BUILD appends to the file and knows nothing of the index.
        with log.open("a") as f:
            f.write(_json.dumps({"at": "2026-01-01T09:00:00", "call_id": "old", "caller": "+12025550102",
                                 "mode": "carried", "outgoing": False, "recordings": [], "note": "",
                                 "started": ""}) + "\n")
        ok("a line another build appended is read next time", _c.get("old") is not None)
        # MORE THAN 200 CALLS, MORE THAN 200 PEOPLE: nobody drops off.
        with log.open("a") as f:
            for i in range(300):
                f.write(_json.dumps({"at": f"2026-02-01T10:{i // 60:02d}:{i % 60:02d}",
                                     "call_id": f"x{i}", "caller": f"+1202555{i % 250 + 200:04d}",
                                     "mode": "carried", "outgoing": False, "recordings": [],
                                     "note": "", "started": ""}) + "\n")
        ppl = _c.people()
        eq("everyone is a person, not just the newest 200 calls' people", len(ppl), 252)
        ok("the quietest person is still there", "+12025550102" in ppl
           and _c.for_person("+12025550102")[0]["call_id"] == "old")
        ok("newest first", list(ppl)[0] == "+12025550103")
        eq("since() is a range, not a scan", len(_c.since("2026-02-01T10:04:00")), 61)
        sm = _c.summary({"+12025550102": "2026-01-01T09:00:00"})
        ok("the list is counted, everyone in it", len(sm) == 252
           and sum(v["calls"] for v in sm.values()) == 302)
        ok("unread counts incoming calls newer than what was seen",
           sm["+12025550102"]["unread"] == 0 and sm["+12025550103"]["unread"] == 0
           and sm[list(sm)[1]]["unread"] >= 1)
        ok("a legacy direction word still merges", _c.person_of({"caller": "to +1202"}) == "+1202")
        # THE INDEX IS DERIVED: lose it and it comes back from the file.
        db.unlink()
        for extra in ("-wal", "-shm"):
            pathlib.Path(str(db) + extra).unlink(missing_ok=True)
        eq("a deleted index is rebuilt from the file", len(_c.recent(None)), 302)
        # A FILE REPLACED, NOT APPENDED (shorter than what was indexed): rebuilt from it whole.
        log.write_text(log.read_text().splitlines(keepends=True)[0])
        eq("a replaced file is read whole again", len(_c.recent(None)), 1)
        # HALF A LINE is left until it is whole.
        with log.open("a") as f:
            f.write('{"at": "2026-03-01T10:00:00", "call_id": "half"')
        ok("half a line is not read", _c.get("half") is None)
        with log.open("a") as f:
            f.write(', "caller": "+12025550109", "mode": "carried"}\n')
        ok("and is, once it is whole", (_c.get("half") or {}).get("caller") == "+12025550109")
    # THE HUB ASKS FOR ONE PERSON IN FULL, and the rest light.
    web = _site_src(pathlib.Path(__file__).parent.parent / "src" / "agentduet_desktop")
    ok("the hub reads its list from the index, one person in full",
       'calls.summary(marks, line)' in web
       and "calls.for_person(who, line=line)" in web)
    hub = (pathlib.Path(__file__).parent.parent / "macos/Sources/AgentDuetShell/HubModel.swift").read_text()
    ok("and the Mac hub names who is open", 'var ask = ["open": picked ?? ""]' in hub)

def test_terms() -> None:
    """The Terms of Use and Privacy Policy: shipped, shown first, agreed to by version (legal.py)."""
    print("\n  -- the terms are agreed to, by version --")
    import pathlib as _p
    import tempfile as _t
    import unittest.mock as _m
    from agentduet_desktop import legal, paths as _paths
    root = _p.Path(__file__).resolve().parent.parent      # the checkout, not the installed package
    with _m.patch.object(_paths, "RUN", _p.Path(_t.mkdtemp()) / "run"):
        ok("nothing agreed on a new install", not legal.agreed() and legal.state()["agreed"] is False)
        ok("an agreement to OTHER words is refused", not legal.agree("an-older-version")
           and not legal.agreed())
        ok("an agreement to these words is kept", legal.agree(legal.VERSION) and legal.agreed())
        ok("with when, and in which edition",
           legal.agreement().get("at") and legal.agreement().get("edition"))
        with _m.patch.object(legal, "VERSION", "a-later-version"):
            ok("NEW TERMS ASK AGAIN: an agreement to the old ones counts as none", not legal.agreed())
        (_paths.RUN / "terms.json").write_text("not json")
        ok("an unreadable record is no agreement", not legal.agreed())
    for name in ("terms", "privacy"):
        shown = legal.text(name)
        ok(f"the {name} text is there", len(shown) > 2000, len(shown))
        ok(f"no review notes left in the {name}", not __import__("re").search(
            r"\[(ENG|GRC|DPO|Legal)\b|DRAFT for review|remove before publishing", shown))
    import fnmatch as _fn
    _ai = __import__("agentduet_desktop.edition", fromlist=["x"]).AI_DATA
    ok("THE RECORDER SHIPS ITS OWN TEXTS and leaves the full ones out — matched as the spec does",
       all(any(_fn.fnmatch(f, g) for g in _ai) for f in ("legal/terms.md", "legal/privacy.md"))
       and not any(_fn.fnmatch(f, g) for g in _ai
                   for f in ("legal/team/terms.md", "legal/team/privacy.md")))
    ok("and both of its texts exist", all((root / "src/agentduet_desktop/legal/team" / n).is_file()
                                          for n in ("terms.md", "privacy.md")))
    ok("packaged by pyproject AND the spec, or the frozen build has none",
       '"legal/team/**/*"' in (root / "pyproject.toml").read_text()
       and '"legal/team/**/*"' in (root / "packaging" / "agentduet-desktop.spec").read_text())
    web = (root / "src/agentduet_desktop/web.py").read_text()
    ok("served, and agreed only through the version shown",
       'web.get("/api/terms", api_terms)' in web and 'web.post("/api/terms", api_terms)' in web
       and "legal.agree(" in web)
    ok("NOT part of needs_setup, which the frozen HTML wizard cannot satisfy",
       "legal" not in web[web.index("def needs_setup"):web.index("def needs_setup") + 3000])
    shell = root / "macos/Sources/AgentDuetShell"
    ok("the native wizard opens on it, and asks it beside needs_setup",
       "case .terms" in (shell / "SetupView.swift").read_text()
       and 'cur["terms_agreed"] as? Bool == false' in (shell / "AppDelegate.swift").read_text())


def test_export_with_a_call() -> None:
    """Help's export can carry ONE call's files — its recording, transcript and raw legs — which is
    what a wrong transcript needs to be reproduced (2026-10-06). Never another call's."""
    print("\n  -- the export, with one call --")
    import io as _io
    import json as _j
    import pathlib as _p
    import tempfile as _t
    import unittest.mock as _m
    import zipfile as _z
    from agentduet_desktop import calls as _c, carry, logbundle
    d = _p.Path(_t.mkdtemp())
    rec = d / "AgentDuet"; rec.mkdir()
    legs = d / "legs"; legs.mkdir()
    mine, other = "20261006T145604-cMINE", "20261006T150000-cOTHER"
    for st in (mine, other):
        (rec / f"{st}.wav").write_bytes(b"RIFF" + b"\0" * 100)
        (rec / f"{st}.txt").write_text("Call: +12025550101\n\n[0:02] you: hello\n")
        for leg in ("caller", "callee"):
            (legs / f"{st}-{leg}.wav").write_bytes(b"RIFF" + b"\0" * 100)
            (legs / f"{st}-{leg}.start").write_text("0.0")
    with _m.patch.object(_c, "LOG", d / "calls.jsonl"), _m.patch.object(_c, "DB", d / "calls.db"), \
         _m.patch.object(_c.paths, "RUN", d), _m.patch.object(carry, "recordings", lambda: rec), \
         _m.patch.object(carry, "legs", lambda: legs):
        _c.record("cMINE", "+12025550101", "carried", recordings=[f"{mine}.wav"])
        _c.record("cOTHER", "+12025550103", "carried", recordings=[f"{other}.wav"])
        z = _z.ZipFile(_io.BytesIO(logbundle.bundle("cMINE")))
        names = set(z.namelist())
        ok("the call's recording and transcript go in", {f"call/{mine}.wav", f"call/{mine}.txt"} <= names, names)
        ok("and both raw legs, with the .start that aligns them",
           {f"call/legs/{mine}-caller.wav", f"call/legs/{mine}-callee.start"} <= names, names)
        ok("NEVER ANOTHER CALL'S FILES", not any("cOTHER" in n for n in names), names)
        info = _j.loads(z.read("call/info.json"))
        ok("without speech-engine metadata", "language_in_effect" not in info, info)
        ok("and the README says a recording is in it", b"RECORDING AND TRANSCRIPT ARE INCLUDED" in z.read("README.txt"))
        plain = set(_z.ZipFile(_io.BytesIO(logbundle.bundle())).namelist())
        ok("without a call, no recording at all — as before", not any(n.startswith("call/") for n in plain), plain)
        ok("an unknown call has no files", logbundle._call_files("nope") is None)
    root = _p.Path(__file__).resolve().parent.parent
    web = (root / "src/agentduet_desktop/web.py").read_text()
    ok("the site refuses an unknown call rather than ignoring it",
       'if call and _calls.get(call) is None:' in web and '"no such call"}, status=404' in web)
    hub = (root / "macos/Sources/AgentDuetShell/HubView.swift").read_text()
    ok("asked for from the call's own menu in the hub",
       'Button("Export for Support…")' in hub and "exportLogsWith(call: call.str(\"call_id\"))" in hub)



def test_recordings_are_aac_on_a_mac() -> None:
    """The kept recording is AAC `.m4a` where macOS's encoder is, WAV otherwise (audiofile.py)."""
    print("\n  -- the recording the owner keeps: .m4a on a Mac, never lost to a format --")
    import math
    import struct
    import subprocess as _sp
    import unittest.mock as mock
    from agentduet_desktop import audiofile, carry
    d = pathlib.Path(tempfile.mkdtemp())
    rate = 24000
    pcm = b"".join(struct.pack("<hh", int(9000 * math.sin(2 * math.pi * 440 * i / rate)), 0)
                   for i in range(rate * 3))
    eq("a stem is the same whichever format it was saved in",
       {carry.stem_of("20261016T090000-c1.m4a"), carry.stem_of("20261016T090000-c1.wav")},
       {"20261016T090000-c1"})
    ok("both formats count as a recording, a transcript does not",
       audiofile.is_recording("a.m4a") and audiofile.is_recording("a.wav")
       and not audiofile.is_recording("a.txt"))

    with mock.patch.object(audiofile, "_afconvert", lambda: None), mock.patch.object(audiofile, "_lame", lambda: None):
        eq("with no encoder a new recording is WAV", audiofile.extension(), ".wav")
        got = audiofile.write(d / "plain.m4a", 2, rate, 2, pcm)
        eq("and asking for .m4a still keeps the call, as WAV", got and got.name, "plain.wav")

    if audiofile._lame():
        got = audiofile.write(d / "owner.mp3", 2, rate, 2, pcm)
        eq("an owner-installed LAME keeps Team calls as MP3", got and got.name, "owner.mp3")
        if got and got.suffix == ".mp3":
            channels, r, width, frames = audiofile.read(got)
            ok("LAME decodes the MP3 it wrote", (channels, r, width) == (2, rate, 2)
               and abs(len(frames) / (channels * width * r) - 3.0) < 0.1)

    def refuse(*a, **k):
        raise _sp.CalledProcessError(1, "afconvert")
    with mock.patch.object(audiofile, "_afconvert", lambda: "/usr/bin/afconvert"), \
         mock.patch.object(audiofile.subprocess, "run", refuse):
        got = audiofile.write(d / "broken.m4a", 2, rate, 2, pcm)
        eq("an encoder that fails keeps the call as WAV", got and got.name, "broken.wav")
        ok("and leaves no half-written file", not list(d.glob(".*.part")))

    with mock.patch.object(audiofile, "_lame", lambda: None):
      if audiofile._afconvert():
          eq("on a Mac a new recording is .m4a", audiofile.extension(), ".m4a")
          got = audiofile.write(d / "call.m4a", 2, rate, 2, pcm)
          eq("written as .m4a", got and got.name, "call.m4a")
          ok("at a fraction of the WAV's size", got and got.stat().st_size < len(pcm) / 8,
             str(got and got.stat().st_size))
          secs = audiofile.seconds(got)
          ok("its length is read back", secs is not None and abs(secs - 3.0) < 0.05, str(secs))
          channels, r, width, frames = audiofile.read(got)
          eq("and it decodes to stereo 16-bit at the call's rate", (channels, r, width), (2, rate, 2))
          ok("the same length", abs(len(frames) / 4 / r - 3.0) < 0.05, str(len(frames) / 4 / r))
          eq("find() prefers the .m4a", audiofile.find(d, "call"), got)
      else:
          print("  (no afconvert here: the AAC half is checked on a Mac)")
    shutil.rmtree(d, ignore_errors=True)

def test_team_only_identity_and_artifacts():
    import ast
    import fnmatch
    import subprocess
    from unittest.mock import patch
    from agentduet_desktop import edition, loginitem, owner, settings, update, install
    root = pathlib.Path(__file__).resolve().parent.parent
    pkg = root / 'src/agentduet_desktop'
    for asked in ('full', 'recorder', 'ai', 'team', ''):
        with patch.dict(os.environ, AGENTDUET_EDITION=asked):
            eq(f'environment {asked!r} cannot change Team',
               (edition.name(), edition.ai(), edition.calls(), edition.home_name(), edition.port()),
               ('team', False, True, '.agentduet-team', 0))
    eq('Team owns its login item', loginitem.LABEL, 'com.b3networks.agentduet-team')
    eq('Team owns its installed command', install.APP_ID, 'agentduet-team')
    with patch.object(owner, '_sections', return_value={'Calls': 'answer', 'Transcripts and assistant': 'yes'}):
        eq('old settings cannot activate AI or answering', (owner.calls(), owner.ai_on()), ('carry', False))
    ok('the removed switch is rejected', settings.set_setting('ai', 'yes').lower().startswith('unknown'))
    ok('speech and model settings are rejected', all(settings.set_setting(k, 'yes').lower().startswith('unknown')
       for k in ('transcription', 'thinking', 'voice', 'language')))
    eq('only Team releases are accepted', [update._own(t) for t in ('team-v1.2.3', 'v1.2.3', 'ai-v1.2.3', 'recorder-v1.2.3')],
       ['v1.2.3', None, None, None])
    ok('release feed is the private Team repository', '/AgentDuet/agentduet-team/releases' in update.FEED)
    forbidden = []
    for p in pkg.rglob('*'):
        if p.is_file() and '__pycache__' not in p.parts:
            rel = p.relative_to(pkg).as_posix()
            if any(fnmatch.fnmatch(rel, g) for g in edition.AI_DATA): forbidden.append(rel)
    ok('AI data is physically absent', not forbidden, str(forbidden))
    ok('AI modules are physically absent', not [m for m in edition.AI_MODULES if (pkg / (m + '.py')).exists()])
    imports = []
    for p in pkg.glob('*.py'):
        for n in ast.walk(ast.parse(p.read_text())):
            if isinstance(n, ast.ImportFrom) and n.level:
                names = [a.name for a in n.names] if n.module is None else [n.module.split('.')[0]]
                imports += [f'{p.name}:{n.lineno}:{name}' for name in names if name in edition.AI_MODULES]
    ok('no retained code imports a deleted AI module', not imports, str(imports))
    swift = '\n'.join(p.read_text() for p in (root / 'macos/Sources').rglob('*.swift'))
    ok('no edition selectors or AI switch remain in Swift', all(x not in swift for x in
       ('#if RECORDER', '#if !RECORDER', '#if AI_ONLY', 'Transcripts and assistant', 'AgentDuetSTT')))
    ok('the speech helper was deleted', not (root / 'macos/Sources/AgentDuetSTT').exists())
    workflow = (root / '.github/workflows/build.yml').read_text()
    ok('build is dispatch-only and Team-only', 'workflow_dispatch:' in workflow and 'inputs.edition' not in workflow
       and '-DTEAM' in workflow and 'audit-team.py' in workflow and 'team-smoke' in workflow)
    import tomllib
    project = tomllib.loads((root / 'pyproject.toml').read_text())['project']
    eq('distribution is Team', project['name'], 'agentduet-team')
    eq('only UI and test extras remain', set(project['optional-dependencies']), {'ui', 'test'})


def main():
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
            except Exception as exc:
                import traceback
                ok(name, False, traceback.format_exc())
    shutil.rmtree(TMP, ignore_errors=True)
    print(f"\n  {PASS} passed, {FAIL} failed")
    if FAILED:
        print("  failing: " + "; ".join(FAILED))
    sys.exit(1 if FAIL else 0)

if __name__ == "__main__":
    main()

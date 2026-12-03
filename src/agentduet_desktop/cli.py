"""The one entry point, so the package works the same on every platform.

The shell scripts it replaces (`start.sh`, `stop.sh`) used `pkill`, `pgrep` and `ss` — fine on
Linux, absent on Windows. Everything they did that mattered is here in Python instead: find the
running daemon, stop it and confirm it actually stopped, refuse to start a second one.

SIGTERM is caught somewhere in the async stack and does not always exit, so `stop` verifies and
escalates rather than reporting success on a signal it merely sent. A stop that lies leaves two
daemons sharing one connector, and the survivor may be running the older code.
"""

import argparse
import os
import signal
import sys
import time

from . import paths

PIDFILE = paths.RUN / "secretary.pid"


# ONE implementation, in service.py. There were two, and only one learned that a zombie
# answers os.kill(pid, 0) — so `run` refused to start against a corpse in the pid file while
# `stop` correctly reported it dead. A duplicated predicate is a predicate that will disagree.
def _running_pid() -> int | None:
    from . import service
    return service.running_pid()




def cmd_run(args) -> int:
    # A hand-over: the outgoing process still holds port 8899 and the connector, and one client
    # per connector is a hard constraint. Wait for it rather than racing it.
    if getattr(args, "after_pid", 0):
        from . import service
        service.wait_for_exit(args.after_pid)
    if (pid := _running_pid()) and not args.force:
        # Launching it again almost always means the person lost the tab or window, not that
        # they want a second daemon. Show them the one that IS running rather than refusing —
        # a refusal, from a double-clicked icon with no terminal, looks like nothing happened.
        from . import shell
        url = shell.site_url(timeout=2)
        if url and not args.headless:
            shell.open_in_browser(url)
            print(f"  already running (pid {pid}) — opened {url}")
        else:
            print(f"  already running (pid {pid}). Use `agentduet-desktop stop` to stop it.")
        return 0
    if args.no_channel:
        os.environ["SECRETARY_CHANNEL"] = "0"
    paths.migrate()
    PIDFILE.parent.mkdir(parents=True, exist_ok=True)
    PIDFILE.write_text(str(os.getpid()))
    from . import secretary_agent, shell
    try:
        if args.headless:
            # No surface opened at all: for a machine nobody is sitting at.
            return secretary_agent.run() or 0
        # The owner's view is the primary surface, so it is opened for them rather than
        # printed as a URL they have to notice, copy and paste with a token attached.
        # A DECLINED WINDOW DECLINES THE BROWSER. `--no-window` meant no native frame and
        # said nothing about a tab, so every fresh throwaway instance seized one.
        return shell.run_with_window(secretary_agent.run, want_window=not args.no_window,
                                     no_browser=args.no_window or args.headless)
    finally:
        PIDFILE.unlink(missing_ok=True)


def cmd_stop(args) -> int:
    """Delegates to service.py so the CLI and the mcp cannot disagree about what stopping means
    — and so the Windows SIGKILL fix lands in both."""
    from . import service
    out = service.service_stop()
    print("  " + out.replace("\n", "\n  "))
    return 0 if out.startswith(("Stopped", "Not running")) else 1


def cmd_status(args) -> int:
    from . import edition
    pid = _running_pid()
    print(f"  edition  : {edition.name()}")
    print(f"  instance : {paths.HOME}")
    print(f"  daemon   : {'running, pid ' + str(pid) if pid else 'stopped'}")
    pass
    # WHAT HAPPENS TO A CALL, before what the call machinery can do. Which mode is active
    # changes the answer to "why did nobody answer my test call?" more than any line below it,
    # and reading `voice: available` while the agent is deliberately not answering is the kind
    # of true-but-misleading report that sends someone debugging the wrong thing.
    # WHICH BACKEND, before anything about what it can do. An instance pointed at a sandbox
    # looks identical to a production one in every other line here, and a sign-in against the
    # wrong environment silently replaces the connector a production DID routes to.
    from . import connector as _conn
    print(f"  backend  : {_conn.environment()}")

    from . import owner as owner_settings
    from . import carry
    # ONE FILE PER CALL, since 2026-09-09. This said "both legs recorded to
    # <recordings>", which is now wrong twice over: the legs are working files under
    # run/legs, and the owner's folder holds one merged stereo recording per call. A
    # status line naming the wrong shape sends someone looking for files that are not
    # there and reports a defect that does not exist.
    print(f"  calls    : CARRIED onward, one recording per call in {carry.recordings()}")
    pass

    # ONLY WHEN THERE IS SOMETHING TO SAY. Read from the cache the daemon's worker writes —
    # `status` must not make a network call, and a line reading "up to date" on a machine that
    # has never reached GitHub would be the confident wrong answer this check exists to avoid.
    from . import update as _upd
    if notice := _upd.summary():
        print(f"  update   : {notice} {_upd.state().get('url', '')}")

    pass

    # THE OWNER VIEW'S SURFACE. Same class as the lines above: pywebview absent means the view
    # silently opens in a browser instead of a window, which looks like a design choice rather
    # than a build that shipped without the dependency.
    from . import shell as _shell
    _w, _wwhy = _shell.window_support()
    if sys.platform == "win32" and getattr(sys, "frozen", False):
        from pathlib import Path
        if (Path(sys.executable).parent.parent / "AgentDuetTeam.exe").is_file():
            _w, _wwhy = True, ""
    print(f"  window   : {'native' if _w else 'browser — ' + _wwhy}")

    pass
    return 0






def cmd_install(args) -> int:
    """The setup page is the normal way in; this is for headless machines and for testing."""
    from . import install
    if args.rollback:
        print("  " + install.rollback(args.rollback).replace("\n", "\n  "))
        return 0
    if args.list:
        cur = install.current_version()
        for v in install.installed_versions():
            print(f"  {'*' if v == cur else ' '} {v}")
        return 0
    print("  " + install.install().replace("\n", "\n  "))
    return 0




def cmd_uninstall(args) -> int:
    from . import uninstall as _uninstall
    print(_uninstall.uninstall(data=args.data, apply=not args.dry_run))
    return 0










def main(argv: list[str] | None = None) -> int:
    from . import version_string
    p = argparse.ArgumentParser(prog="agentduet-team", description=__doc__.split("\n")[0])
    p.add_argument("--version", action="version", version=version_string())
    sub = p.add_subparsers(dest="cmd", required=False)

    from . import edition
    pass

    r = sub.add_parser("run", help="start the daemon in the foreground")
    r.add_argument("--no-channel", action="store_true",
                   help="owner site only; do not connect to DDUET (one client per connector)")
    r.add_argument("--force", action="store_true", help="start even if one appears to be running")
    r.add_argument("--no-window", action="store_true",
                   help="open the owner view in your browser instead of an app window")
    r.add_argument("--after-pid", type=int, default=0,
                   help="wait for this pid to exit first (used when handing over after install)")
    r.add_argument("--headless", action="store_true",
                   help="open nothing; just run (for a server or a machine nobody is at)")
    r.set_defaults(fn=cmd_run)

    s = sub.add_parser("stop", help="stop the daemon, and verify it stopped")
    s.set_defaults(fn=cmd_stop)

    st = sub.add_parser("status", help="what is installed, attached and running")
    st.set_defaults(fn=cmd_status)

    ins = sub.add_parser("install", help="install this binary, or roll back to an older one")
    ins.add_argument("--list", action="store_true", help="show installed versions")
    ins.add_argument("--rollback", metavar="VERSION", default="",
                     help="point the command back at an older installed version")
    ins.set_defaults(fn=cmd_install)


    un = sub.add_parser("uninstall", help="undo what installing this left behind")
    # SEPARATE FLAGS, because these are different decisions. Models are re-downloadable disk;
    # the instance is knowledge, recordings and credentials. One flag for both would make
    # "free up 5 GB" and "delete what it learned about me" the same keystroke.
    un.add_argument("--data", action="store_true",
                    help="also delete your instance: call records and credentials")
    un.add_argument("--dry-run", action="store_true",
                    help="say what would be removed and change nothing")
    un.set_defaults(fn=cmd_uninstall)

    pass

    # Double-clicked from a file manager there are no arguments and often no terminal, so a
    # usage message would be a window that flashes and vanishes. No arguments therefore means
    # the thing a person wants: start, and open the owner's view.
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        argv = ["run"]
    args = p.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())

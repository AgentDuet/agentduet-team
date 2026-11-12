"""Remove Team registration and, only when explicitly requested, its instance data."""

from __future__ import annotations

import os
import pathlib
import shutil
import subprocess

from . import edition, install, loginitem, paths

#: The Swift shell answers this and exits without becoming an application. Only the bundle can
#: unregister its own login item — SMAppService.mainApp means "the caller's app", so asking from
#: this CLI binary would be asking about something with no bundle at all.
#:
#: Defined in loginitem, which owns both directions now — it was declared here as well, and two
#: string literals for one command-line contract is how the register and unregister halves drift
#: apart.
UNREGISTER_FLAG = loginitem.UNREGISTER_FLAG


def _bytes(p: pathlib.Path) -> int:
    if p.is_symlink():
        return 0
    try:
        if p.is_file():
            return p.stat().st_size
    except OSError:
        return 0
    total = 0
    for f in p.rglob("*"):
        try:
            if f.is_file() and not f.is_symlink():
                total += f.stat().st_size
        except OSError:
            pass
    return total


def _human(n: int) -> str:
    size = float(n)
    for unit in ("B", "KB", "MB"):
        if size < 1024:
            return f"{size:.0f} {unit}"
        size /= 1024
    return f"{size:.1f} GB"




def app_bundle() -> pathlib.Path | None:
    """The installed .app, if it is where a Mac user would have dragged it."""
    for base in (pathlib.Path("/Applications"), pathlib.Path.home() / "Applications"):
        app = base / "AgentDuet Team.app"
        if (app / "Contents/MacOS/AgentDuet Team").is_file():
            return app
    return None


def survey() -> list[tuple[str, str, str]]:
    """(tier, what, where and how big) for everything this install can have left behind."""
    rows: list[tuple[str, str, str]] = []
    link = install.installed_path()
    if link.exists() or link.is_symlink():
        rows.append(("registration", "installed command", str(link)))
    if install.VERSIONS_DIR.is_dir():
        rows.append(("registration", "installed payloads",
                     f"{install.VERSIONS_DIR} ({_human(_bytes(install.VERSIONS_DIR))})"))
    if loginitem.MAC_PLIST.is_file():
        rows.append(("registration", "legacy login item", str(loginitem.MAC_PLIST)))
    pass
    if paths.HOME.is_dir():
        rows.append(("data", "your instance", f"{paths.HOME} ({_human(_bytes(paths.HOME))})"))
    app = app_bundle()
    if app:
        rows.append(("app", "the app itself", f"{app} — drag it to the Trash yourself"))
    return rows


def _rm(p: pathlib.Path) -> str:
    try:
        if p.is_symlink() or p.is_file():
            p.unlink()
        elif p.is_dir():
            shutil.rmtree(p)
        else:
            return f"    already gone: {p}"
        return f"    removed {p}"
    except OSError as exc:
        return f"    could NOT remove {p}: {exc}"


def _unregister_login_item(apply: bool) -> list[str]:
    """Both mechanisms, and the bundle one first while it can still answer."""
    out = []
    app = app_bundle()
    if app:
        shell = app / "Contents/MacOS/AgentDuet Team"
        if not apply:
            out.append(f"    would run: {shell} {UNREGISTER_FLAG}")
        else:
            try:
                done = subprocess.run([str(shell), UNREGISTER_FLAG],
                                      capture_output=True, text=True, timeout=30)
                said = (done.stdout or done.stderr or "").strip()
                out.append("    " + (said or f"exit {done.returncode}"))
            except (OSError, subprocess.SubprocessError) as exc:
                out.append(f"    could not ask the app to unregister it: {exc}")
    else:
        # SAY SO RATHER THAN SKIP. If the app has already been trashed, the registration may
        # still be live and only System Settings can clear it now.
        out.append("    no installed .app found — if it was already moved to the Trash while "
                   "Start at Login was on, clear it in System Settings -> General -> Login Items")
    if loginitem.MAC_PLIST.is_file():
        out.append("    " + (loginitem.remove_login_item().strip().splitlines()[-1] if apply
                             else f"would remove {loginitem.MAC_PLIST}"))
    return out




def uninstall(*, data: bool = False, apply: bool = True) -> str:
    out: list[str] = []
    verb = "" if apply else "would "

    from . import service
    if service.running_pid():
        out.append(f"  {verb}stop the daemon")
        if apply:
            out.append("    " + service.service_stop().strip().splitlines()[-1])

    out.append(f"  {verb}unregister the login item")
    out += _unregister_login_item(apply)


    out.append(f"  {verb}remove the installed command")
    for p in (install.installed_path(), install.VERSIONS_DIR,
              install.DESKTOP_DIR / f"{install.APP_ID}.desktop"):
        if p.exists() or p.is_symlink():
            out.append(_rm(p) if apply else f"    would remove {p}")

    if data:
        out.append(f"  {verb}delete your instance")
        out.append(_rm(paths.HOME) if apply else
                   f"    would remove {paths.HOME} ({_human(_bytes(paths.HOME))})")

    out.append("")
    if not data:
        # THE PART AN OWNER WOULD NOT GUESS. "Keep my data" also keeps the credentials, and this
        # is the only moment anyone is thinking about the directory at all.
        out.append(f"  KEPT: {paths.HOME} ({_human(_bytes(paths.HOME))})")
        out.append("    call records and .env, which holds your connector")
        out.append("    credential. Delete it with `--data`, or remove the folder yourself.")
    app = app_bundle()
    if app:
        out.append(f"  LAST STEP: drag {app} to the Trash.")
        out.append("    Do it after this command, never before — only the app itself can")
        out.append("    unregister its login item.")
    return "\n".join(out)

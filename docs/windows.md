# Windows development and release

Team uses an unpackaged native WinUI 3 shell. The local Python service owns the
connector, authentication, company lines, call recording and history. The shell attaches to
its token-protected loopback site and launches the windowless PyInstaller daemon only when
none answers. The installer is per-user and keeps Team separate from Recorder: executable,
AppId, Start menu entry, Startup entry, `%USERPROFILE%\.agentduet-team` and
`team-v...` update feed all use Team identity.
Both apps can be installed and run together; each needs its own provisioned connector because
the platform permits only one live client per connector.

## Build on Windows x64

Use Python 3.12, .NET 8 SDK, Inno Setup 6 and PowerShell. From the repository root:

```powershell
python -m pip install ".[test]" pyinstaller pip-licenses
python tests/test_recorder.py
python tests/test_concurrency.py 10
python -m PyInstaller --noconfirm --distpath dist-bin packaging/agentduet-desktop.spec
python packaging/windows/audit.py
$env:AGENTDUET_HOME = Join-Path $env:TEMP 'team-smoke'
python packaging/windows/smoke.py
dotnet publish windows/AgentDuetTeam/AgentDuetTeam.csproj -c Release -r win-x64 --self-contained true -o dist-bin/winui
pip-licenses --with-license-file --no-license-path --with-notice-file --format=plain-vertical --ignore-packages pip-licenses prettytable wcwidth pip setuptools wheel --output-file dist-bin/THIRD-PARTY-NOTICES.txt
& 'C:\Program Files (x86)\Inno Setup 6\ISCC.exe' packaging/windows/team.iss
```

The Windows workflow performs the same build and uploads an artifact to this private
repository. It never publishes to a public package feed. For release, review the workflow
run and installer on a clean Windows machine before creating a `team-v...` release. Then use
`attach-windows-release` with that verified run ID and tag; do not rebuild a release artifact.

## Device verification

On a clean x64 Windows 10 2004+ or Windows 11 account, install without elevation. Confirm
the WinUI window and tray icon open; sign in through the system browser; accept terms;
choose a recordings folder; and check company lines and callers. Place incoming and outgoing
test calls on the company's connector, including two simultaneous calls. Confirm each has
one playable two-sided recording, the correct caller and line, and no audio from another
call. Test playback, naming, deletion, log export, sign-out and reconnect. Close the window
during a call, sign out of Windows and back in with Start at Login enabled, then verify the
daemon and new recordings. Check that Recorder remains installed, running and unchanged.

The CI smoke test proves the frozen daemon starts, binds the loopback API and rejects an
unauthenticated request. It cannot prove WinUI rendering, installer permissions,
company telephony, or recording persistence across an actual Windows
login. Those require the device verification above.

# Install AgentDuet Team

## macOS

Use the verified `agentduet-team-macos-arm64.dmg` from an approved `team-v...` release on the
[Team releases page](https://github.com/AgentDuet/agentduet-team/releases).
On an Apple-silicon Mac with macOS 14 or later, open the DMG, drag AgentDuet Team into Applications, and launch it. Complete sign-in and folder permissions.

Settings and credentials live in `~/.agentduet-team`. Recordings live in the folder selected
in the app. Closing the window leaves the app running; Quit stops it. Start at Login is an
explicit setting and belongs only to Team.

To remove the app, turn off Start at Login before moving it to Trash. Keep or remove your
recordings and `~/.agentduet-team` separately and deliberately; they are your data.

Source setup and verification commands are in [CLAUDE.md](CLAUDE.md).

## Windows

Download the verified `agentduet-team-windows-x64.exe` from an approved `team-v...` release
on the [Team releases page](https://github.com/AgentDuet/agentduet-team/releases).
Run it as your normal Windows user; it installs under your profile without administrator rights. The installer includes the Python recording backend,
the WinUI 3 and .NET runtimes. Open AgentDuet Team
from the Start menu, sign in, accept the Team terms, and choose a recordings folder.

Closing the window keeps Team in the notification area and keeps recording. Use its tray
menu to reopen or quit. Start at Login is an explicit setting; it starts only the Team daemon.
Settings and credentials live in `%USERPROFILE%\.agentduet-team`. The
installed app lives under `%LOCALAPPDATA%\Programs\AgentDuet Team`. Recordings live in
the folder chosen in the app. Uninstall removes the app and its startup entry, leaving
settings and recordings for you to remove separately if wanted.

Windows source setup and release verification are in [docs/windows.md](docs/windows.md).

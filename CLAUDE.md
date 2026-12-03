# AgentDuet Team

Standalone macOS and Windows app for recording company calls. Team carries calls between humans and
records both sides; it contains no ASR, transcription, model runtime, assistant, or AI tools.
The sibling `../agentduet-desktop` checkout is reference only. Never modify it from this project.

## Identity and architecture

- Private repository: `AgentDuet/agentduet-team`. Preserve its Git history and origin.
- Only edition: `team`. `edition.py` defines the identity and the AI denylist used by tests
  and the bundle audit. Those modules, libraries and assets must stay absent.
- Instance: `~/.agentduet-team`, or an explicit `AGENTDUET_HOME` override.
- App and login-item identity: `com.b3networks.agentduet-team`.
- Loopback port: `0` (OS-selected). The shell reads `run/site-url`; never assume port 8899.
- Releases use `team-v...` and the Team repository. A private release feed may be unavailable
  to an unauthenticated install; recording must continue normally.
- `src/agentduet_desktop/` retains its internal Python package name to avoid gratuitous churn.
  The command installed by Python is `agentduet-team`; the bundled daemon executable retains
  `agentduet-desktop` as the shell's internal launch protocol.
- `carry.py` captures calls, `merge.py` aligns and merges the legs, `calls.py` indexes them,
  and `web.py` serves the token-protected local API. `secretary_agent.py` is the call-only daemon.
- `macos/Sources/AgentDuetShell/` is the macOS native UI, built with `-D TEAM`.
- `windows/AgentDuetTeam/` is the native WinUI 3 shell. It calls the local Team API,
  starts the windowless Python daemon, and stays in the tray when the window closes.
- Setup seeds `templates-team/`; Terms and Privacy Policy are under `legal/team/`.

## Working rules

Never wipe the real instance or touch another app's login item. Use a temporary
`AGENTDUET_HOME` for checks. One connector has one live client: tests must not claim the
owner's connector. Use `--headless --no-channel` for daemon smoke tests.

Keep recording storage, call deletion, credential redaction, loopback authentication,
call isolation and sign-out teardown covered by tests. A green `status` does not prove a
bootable daemon: start it and verify that its API binds and responds.

On macOS, test UI changes in the native app with `./dev-app.sh`. SwiftPM uses Command Line
Tools; use `@StateObject` with `Local<Value>` where `@State` macros require Xcode plugins.

## Development and checks

Python 3.12 or newer:

```sh
uv venv --python 3.12 .venv-build
uv pip install --python .venv-build/bin/python -e '.[test]'
.venv-build/bin/python tests/test_rules.py
.venv-build/bin/python tests/test_recorder.py
PYTHONPATH=src .venv-build/bin/python tests/test_concurrency.py 10
swift build --package-path macos -c release -Xswiftc -warnings-as-errors -Xswiftc -DTEAM --product AgentDuetShell
```

`test_recorder.py` keeps its historical filename but tests Team: actual source absence of
AI modules/data, blocked AI library imports, every core module, audio merge/delete, daemon
startup and API routes. Concurrency uses ten synthetic 30-second calls, each with distinct
per-side tones; it does not contact the telephony platform.

Windows builds run in `.github/workflows/windows.yml`: PyInstaller freezes the Team daemon,
`dotnet publish` includes the .NET and Windows App SDK runtimes, and Inno Setup makes a per-user
installer. The workflow boots the frozen daemon and checks
the authenticated API. See [Windows setup](docs/windows.md) for the build and device checklist.

## Build and release

`build.yml` is manually dispatched and builds only Team for Apple silicon. Dependencies
are pinned in `requirements.txt`; regenerate on an Apple-silicon Mac with `packaging/lock.sh`.
Install the current package before PyInstaller: package data is collected from the installed
copy. Assemble the Swift shell around the unsigned PyInstaller `.app`, then sign the finished
bundle. Never pass the COLLECT directory as the daemon bundle.

The workflow boots the frozen daemon, audits the bundle for AI/ASR, checks the macOS deployment
floor, and signs/notarizes when the required secrets are configured. Verify the artifact before
creating a `team-v...` release. Attach that verified run, never a rebuild. Check Gatekeeper on
the app and the stapled ticket on the DMG. Do not infer either from a version string.

Commits require DCO sign-off (`git commit -s`). This initial import is one commit after pruning
and checks. Show the deletion inventory before the first push; push nothing without the
owner's explicit approval. Later changes use reviewed pull requests.

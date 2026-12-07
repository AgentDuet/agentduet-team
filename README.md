# AgentDuet Team

Record company calls on your own Mac, without ASR or AI.

AgentDuet Team carries calls to their destination and records both sides. Its native macOS
window shows company lines, callers and call history, with playback, deletion and log export.
Sign in, grant folder access, and choose where recordings are kept.

- Separate app: `com.b3networks.agentduet-team`, with its own login item.
- Separate settings and state: `~/.agentduet-team`.
- An OS-selected loopback port lets it run beside other AgentDuet apps.
- No transcription, assistant, model downloads or AI dependencies.

Recordings are stored on your machine. Call audio traverses the telephony platform; this does
not mean media never leaves the machine. iCloud sync is off unless explicitly enabled.

It targets Apple-silicon Macs running macOS 14 or later. Releases use the `team-v...` prefix.
An unavailable update check does not stop recording.

For development and the required checks, see [CONTRIBUTING.md](CONTRIBUTING.md). For the
product scope, see [features](docs/features.md). The internal Python package remains `agentduet_desktop`; the
installed command is `agentduet-team`.

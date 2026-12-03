# AgentDuet Team

Record company calls on your Mac or Windows PC, without ASR or AI.

AgentDuet Team carries calls to their destination and records both sides. Its macOS and Windows
windows show company lines, callers and call history, with playback, deletion and log export.
Sign in, grant folder access, and choose where recordings are kept.

- Separate app: `com.b3networks.agentduet-team`, with its own login item.
- Separate settings and state: `~/.agentduet-team`.
- An OS-selected loopback port lets it run beside other AgentDuet apps.
- No transcription, assistant, model downloads or AI dependencies.

Recordings are stored on your machine. Call audio traverses the telephony platform; this does
not mean media never leaves the machine. iCloud sync is off unless explicitly enabled.

This is the private `AgentDuet/agentduet-team` repository. It targets Apple-silicon Macs running
macOS 14 or later and x64 PCs running Windows 10 2004 or later. Distribution and releases use the
`team-v...` prefix. Unauthenticated
update checks cannot read private GitHub releases; an unavailable check does not stop recording.

For installation, see [INSTALL.md](INSTALL.md). For development and the required checks, see [CLAUDE.md](CLAUDE.md). For the product scope, see
[features](docs/features.md). The internal Python package remains `agentduet_desktop`; the
installed command is `agentduet-team`.

# AgentDuet Team features

AgentDuet Team records company calls on one Mac or Windows PC. It carries calls between people; it does
not answer as an agent, recognize speech, transcribe, summarize or provide an assistant.

- Sign in through the system browser and connect to the provisioned phone connector.
- Record incoming and outgoing calls, with both sides aligned in one playable file.
- Browse company lines, callers and call history in a native macOS or WinUI 3 window.
- Name callers, use permitted Contacts names, play recordings and delete a call's files.
- Choose a recordings folder. On macOS, explicitly opt in to iCloud sync if wanted.
- Run at login using Team's own login item.
- Export diagnostic logs with credentials redacted, optionally including one selected call.
- Keep separate state, bundle identity, loopback port and releases from other AgentDuet apps.

Call metadata is written beside the recording; no transcript body is created or displayed.
The ten-call synthetic concurrency check verifies recording completeness and separation, not
live platform capacity. Message archiving and answering through the computer are not enabled.

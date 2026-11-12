# AgentDuet Team capacity

One daemon serves one company connector, carrying incoming and outgoing calls concurrently.
Each call writes two independent audio streams; a single background worker aligns and merges
completed legs. The call index is derived from the append-only call log and can be rebuilt.

`tests/test_concurrency.py 10` generates ten simultaneous 30-second calls with distinct tones
on each side. It checks that all recordings exist, have the expected length and do not contain
another call’s audio. It exercises real capture and merge code using fake SDK call objects.
It does not establish live network, connector, telephony-provider or production capacity.

Recordings consume disk until deleted. Keep enough free space for active legs and queued
merges as well as completed recordings. CPU, memory and merge time depend on the machine and
available audio encoder. There is no ASR or AI workload.

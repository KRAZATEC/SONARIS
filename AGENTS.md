# SONARIS engineering rules

Read both supplied specifications and docs/IMPLEMENTATION_STATUS.md before
changes. The production blueprint governs technical decisions. Inspect Git,
preserve local work, implement only the requested phase and stop at its gates.
Record commands, exits, measurements and blockers. Document deviations in an
ADR and obtain approval for incompatible changes.

Keep core logic independent of HTTP. Use local CPU, loopback, migrations,
UUID artifacts and UTC. Protect private audio, default retention off, validate
inputs and support deletion. No transcription or identity tracking.
Distinguish classifier output, labels, inference, simulation and abstention.
Keep raw scores separate from probabilities and activity. Never derive SPL or
source positions from class scores. Declare units, versions, seeds, support
and uncertainty. Never invent results or substitute test models for inference.

Use `uv sync --locked` and the README verification commands including
`uv run --locked pytest` and `uv run --locked mypy`. Keep uv.lock current.
Do not distribute assets without verified rights.

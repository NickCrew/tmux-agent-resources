# Agent guidance

This independent tmux source plugin uses Python 3.9+ and the standard library.
`scripts/resources.py` owns pane roots, native ps snapshots, adapter validation,
ancestry attribution, reports, and manual popup interaction. `runtime.py` owns
bounded collectors and terminal interaction. No companion plugin is imported.

Run `mise run check`. Native tests use explicitly created process fixtures and
private tmux sockets under `~/tmp`; never operate the person's daily server in
a test. Only those owned fixtures may be signaled during cleanup.

CPU/RSS are observations, not instantaneous load or unique physical memory.
Ancestry is not ownership. Preserve null metrics, source age, coverage, PID/start
recheck failures, and platform-specific CPU bases. Use executable names only,
not command arguments. No kill/restart controls, daemon, agent identity inference,
or automatic refresh. Explicit JSON argv adapters replace only process inventory;
local native root verification remains required. Keep keys opt-in and preserve
other plugins' exports, status formats, and hooks.

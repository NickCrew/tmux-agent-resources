# Tests

Run `mise run check` for all local checks. Python 3.9+ runs the contract suite
without tmux: `python3 -m unittest discover -s tests -p 'test_resources.py' -v`.

Contract tests cover nearest-root attribution, nested barriers, unavailable and
changed roots, duplicate PID ambiguity, missing metrics, ancestry cycles, ps
column parsing, local provider schemas, CPU values above one core, bad numeric
values, and sorting unknowns last.

Native tests create a parent/child process family and an unrelated helper. They
verify actual descendant inclusion, helper exclusion, RSS presence, argument
omission, an exited root, custom reader failure, exact pane/session targeting,
linked appearance deduplication, and opt-in key/export isolation. A private tmux
client on a PTY opens the popup, sorts, views a tree, refreshes, cancels, and
checks the fixture remains alive. All fixtures and sockets live under `~/tmp`.
Only explicitly created fixture processes are cleaned up. No daily server is
used. Linux CI installs procps and exercises the same native suite; macOS needs
a local native run. CI also checks contracts on Python 3.9.

These tests do not prove whole-host visibility, detached service ownership,
atomic snapshots, subsecond PID reuse prevention, unique RSS accounting,
instantaneous CPU, or arbitrary third-party reader correctness. Those are
explicit limits in the [README](../README.md) and [contract](../docs/contracts.md).

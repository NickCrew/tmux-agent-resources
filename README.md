# tmux Agent Resources


<img src="logo.png" width="160" alt="Agent Workflows collection logo">

Inspect the processes observed beneath each tmux pane, with CPU and resident
memory totals. Open a process tree, sort panes, and refresh when needed. This
is an independent source plugin: no Stagehand installation, agent provider,
other plugin, Python package, daemon, or service registry is required.

These are observations of parent/child ancestry. They do not establish which
agent or task owns a process. Detached helpers and external services can be
missing. Unknown metrics remain unknown, rather than becoming zero.

## Install

Requires Bash, Python 3.9+, tmux 3.2+ for popups, and native `ps` on macOS or
Linux/WSL (procps). Optional `less` pages long trees. Access to the private
GitLab repository is required. Add this TPM entry:

```tmux
set -g @plugin 'NickCrew/tmux-agent-resources'
set -g @agent-resources-key 'M-r'
```

Install through TPM, or clone the repository and run `agent-resources.tmux` from
inside tmux. No key is bound unless configured. The example binds prefix then
Meta-r; choose any free prefix key. The plugin exports `@agent_resources_command`
with the standalone launcher path and does not modify status formats or hooks.

## Use

In the popup, `n`/`p` selects a pane, `v` opens its tree, `c` sorts CPU, `m` sorts
RSS, `r` collects a new snapshot, and `q`/Escape closes. Exit `less` with `q` when
a long tree needs paging. Sorting and selection reuse the current snapshot.
There is no background polling or process control.

The TPM checkout is also the CLI:

```bash
~/.config/tmux/plugins/tmux-agent-resources/scripts/agent-resources show
~/.config/tmux/plugins/tmux-agent-resources/scripts/agent-resources show --pane %3 --json
~/.config/tmux/plugins/tmux-agent-resources/scripts/agent-resources show --session project --sort rss
~/.config/tmux/plugins/tmux-agent-resources/scripts/agent-resources show --pid 1234 --json
```

Without a target, inspect live panes on the connected/default tmux server.
Session matching is exact, and pane targets require stable `%N` IDs. `--pid`
works without tmux. Set `AGENT_RESOURCES_PYTHON` to select a Python executable.
Success, including a report with warnings or unknown metrics, exits 0. Invalid
targets, missing tmux inventory, and unsupported platforms exit 1; Ctrl+C exits
130. Consumers must inspect warnings and each root's attribution status.

## Interpret the numbers

CPU comes directly from `ps`: macOS reports a decaying average, and Linux procps
uses CPU time divided by elapsed process lifetime. These are different bases,
not instantaneous load samples. CPU can exceed 100% for processes using several
cores. RSS is resident memory in KiB; summed RSS can count shared pages more
than once. See the [Apple ps source manual](https://raw.githubusercontent.com/apple-oss-distributions/adv_cmds/main/ps/ps.1)
and [Linux procps manual](https://man7.org/linux/man-pages/man1/ps.1.html).

Linked panes count once. Nested pane trees are assigned to their nearest
observed pane root. The tool rechecks pane bindings and root PID/start time;
changed, unavailable, or ambiguous roots have unknown totals. Reads are not
atomic, and start times have one-second resolution, so rapid PID reuse and
changes during collection remain possible. Exited, hidden, detached, reparented,
and external processes can be absent. Collector helpers can appear in the pane
that launches the report. Executable names are shown, not command arguments.

## Bring your own process reader

The native reader works immediately. To replace its inventory, configure an
explicit JSON argv array, or pass `--process-command` on the CLI:

```tmux
set -g @agent-resources-process-command '["/absolute/path/to/local-process-reader"]'
```

Readers receive root IDs/PIDs as JSON on stdin and return a local-PID snapshot.
Native `ps` still verifies root identity. A remote/container PID namespace
cannot be substituted for the host's local namespace. Provider timestamps,
coverage and CPU basis remain visible; provider metrics are producer claims.
The [adapter contract](docs/contracts.md) and [empty example](examples/process-provider.py)
show the format and limits. No shell evaluation or tool discovery is involved.

See the [documentation index](docs/NAVIGATOR.md), [contributor guide](CONTRIBUTING.md),
and [test coverage](tests/README.md). The plugin is distributed by source ref;
there is no package release or installation dependency on companion plugins.

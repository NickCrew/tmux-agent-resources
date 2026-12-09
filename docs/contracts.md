# Process reader and report contracts

## Optional process reader

Configure `@agent-resources-process-command`, or use `--process-command`, with a
JSON argv array of 1 to 32 non-empty strings, each at most 4096 characters.
The command runs without a shell, inherits the environment/current directory,
and receives this JSON request on stdin:

```json
{"schema":"tmux-agent-resources/request/1","pid_scope":"local","roots":[{"id":"%3","pid":1234}],"identity_basis":"UTC ps lstart normalized to ISO UTC seconds"}
```

Return one JSON object on stdout and exit 0:

```json
{
  "schema": "tmux-agent-resources/processes/1",
  "pid_scope": "local",
  "observed_at": "2026-11-17T20:00:00+00:00",
  "cpu_basis": "describe the measurement interval and percentage basis",
  "coverage": "describe which local processes are visible and omitted",
  "processes": [
    {"pid":1234,"ppid":1,"started_at":"2026-11-17T19:00:00+00:00",
     "command":"python3","cpu_percent":null,"rss_kib":8192}
  ]
}
```

PIDs must be unique positive 32-bit signed integers; parent IDs may be zero.
Cycles reject the whole snapshot. Timestamps require timezones and normalize to
UTC seconds. `command` is an executable name, at most 4096 characters; readers
must not supply arguments. CPU is a finite non-negative percentage or null;
RSS is a non-negative 64-bit signed KiB integer or null. CPU basis and coverage
are required non-empty strings, at most 500 characters each. Extra fields are
ignored. This adapter replaces the inventory, not tmux pane discovery or native
root identity verification. Root `started_at` must match native UTC `ps lstart`
at second precision. Other PID namespaces are unsupported.

The reader has a two-second deadline, 128 KiB input limit, 4 MiB combined
stdout/stderr limit, and 20000-process limit. Native reads have five seconds
and the same output/process limits. On source or root-probe failure, root
metadata remains available with unknown totals and warnings. A failed tmux
inventory cannot safely identify roots and is a command error. Stderr content
is discarded. Cleanup signals only the collector's own subprocess group,
never the observed target process tree. Configured readers are user-selected
executables and are responsible for their own behavior.

## Report

`show --json` emits `tmux-agent-resources/report/1`. Top-level fields include
platform, source (`ps` or `command`), producer observation time, age in seconds,
CPU basis, coverage, warnings, attribution limits, roots, and the count of
visible process records outside the selected roots. A future timestamp has
unknown age and a warning. Custom metrics and coverage are producer-reported,
not independently measured by the plugin.

Each root includes stable ID, PID, label, linked appearances, attribution,
process records with depth, process count, CPU/RSS sums, and known metric counts.
A total is null if any assigned process has an unknown metric, or no process
can be assigned. Known zero is distinct from null. Attribute states are:

| State | Meaning |
| --- | --- |
| `observed` | Root is present and matches its native identity recheck |
| `pane_changed` | Pane PID binding changed during collection |
| `root_changed` | The root's start time changed during collection |
| `root_unavailable` | Inventory or identity probe could not observe the root |
| `duplicate_root` | More than one pane claims the same root PID |

Every pane root is an ancestry barrier, including invalid roots. Valid
processes go to their nearest valid root; they never spill through an invalid
nested root into a parent's totals. Linked appearances share one root. Missing
parents stop traversal. Root rechecks reduce races but do not make a snapshot
atomic or eliminate PID reuse within a second. Descendant identities are not
rechecked individually. Ancestry does not establish ownership or task identity.

Text and terminal labels escape control characters. JSON retains data with
JSON escaping. Native `ps` requests `comm`, not command arguments; configured
readers must honor that same privacy contract. No provider string becomes an
executable, shell command, or path unless explicitly configured by the user.

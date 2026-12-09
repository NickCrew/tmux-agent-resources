# Contributing

## Distribution

This independent plugin is distributed as a TPM source checkout. Consumers can
pin a source ref. No package registry or build artifact is involved. Automatic
versions and a changelog are deferred until consumers need release tags, as in
the existing collection. Source commits and merge requests identify deliveries.
The source-ref exception to the private engineering baseline is maintained by
@nick.ferguson; demand for version-pinned releases is the condition for adding
automatic tags.

## Validation

Mise pins Python 3.13.11; Python 3.9 is the runtime floor. No Python packages are
installed. Native integration tests require tmux and macOS `ps` or Linux procps;
optional less enables paging, and ShellCheck validates wrappers.

```bash
mise trust
mise run install
mise run check
```

The gate checks shell syntax, ShellCheck, Python compilation, Markdown targets,
whitespace, attribution contracts, native process families, and private tmux
popup behavior. CI runs the gate on Linux and a separate Python 3.9 contract
suite. `clean` removes known Python bytecode directories. See [tests](tests/README.md)
for coverage and platform boundaries.

## Contracts and delivery

Preserve unknowns, measurement bases, source age, coverage, and attribution
limits. Do not infer agent/task ownership or add process controls. Keep native
reads free of command arguments and readers as explicit JSON argv arrays.
The runtime remains standard library plus native tools. Borrow local source
patterns rather than importing a companion plugin. Keys remain unbound until
configured; preserve other command exports, formats, and hooks.

Start task branches from `master` in `.worktrees/`. Use scoped Git Fence preview
and expected-tree commits, Conventional Commit MR titles, and green CI before
merging. Preserve unrelated work and update the collection roadmap for scope.

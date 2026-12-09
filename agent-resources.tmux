#!/usr/bin/env bash
# The popup borrows the pane directory through tmux, never shell interpolation.
set -euo pipefail
current_dir=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
command_path="$current_dir/scripts/agent-resources"
tmux set-option -g @agent_resources_command "$command_path"
key=$(tmux show-option -gqv @agent-resources-key)
if [[ -n "$key" ]]; then
	printf -v launcher '%q' "$command_path"
	tmux bind-key -N 'Inspect pane resources' "$key" display-popup -E -w 90% -h 85% \
	  -d '#{pane_current_path}' "$launcher view"
fi

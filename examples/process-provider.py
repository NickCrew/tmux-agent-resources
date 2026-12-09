#!/usr/bin/env python3
"""A schema-only adapter: replace the empty inventory with your local-PID reader."""
from __future__ import annotations
from datetime import datetime, timezone
import json
import sys
request=json.load(sys.stdin)
assert request['schema']=='tmux-agent-resources/request/1' and request['pid_scope']=='local'
print(json.dumps({'schema':'tmux-agent-resources/processes/1','pid_scope':'local',
                  'observed_at':datetime.now(timezone.utc).isoformat(),
                  'cpu_basis':'unknown, example has no metrics','coverage':'Example only; no process records supplied',
                  'processes':[]}))

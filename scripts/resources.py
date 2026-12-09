"""On-demand process observations, with bounded pane ancestry and metric claims."""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
import json
import math
import os
import re
import sys
from typing import Optional

from runtime import ResourceError, command_argv, execute, inline, keypress, page, tmux_option

REPORT_SCHEMA = 'tmux-agent-resources/report/1'
PROCESS_SCHEMA = 'tmux-agent-resources/processes/1'
REQUEST_SCHEMA = 'tmux-agent-resources/request/1'
PROCESS_LIMIT = 4194304
MAX_PROCESSES = 20000
PS_FORMAT = 'pid=,ppid=,pcpu=,rss=,lstart=,comm='
CPU_BASIS = {'Darwin': 'ps decaying CPU average, platform-specific interval',
             'Linux': 'ps CPU-time/elapsed-time percentage, process lifetime'}
LIMITS = [
    'Observed parent/child ancestry is not ownership or agent/task identity.',
    'Detached/reparented helpers, external services, and hidden/exited processes may be missing.',
    'CPU is platform-reported, not an instantaneous sample; RSS sums can count shared pages more than once.',
    'Snapshots are not atomic. Root PID/start checks have one-second resolution; rapid PID reuse remains possible.',
    'Linked panes count once; nested pane trees belong to their nearest observed pane root.',
    'Collector/helper processes may appear when the command is launched inside an observed pane.',
]


def utc(value):
    if not isinstance(value, str) or len(value) > 100:
        raise ResourceError('invalid process timestamp')
    try:
        stamp = datetime.fromisoformat(value.replace('Z', '+00:00'))
        if stamp.tzinfo is None: raise ValueError()
    except ValueError as exc:
        raise ResourceError('process timestamps require an ISO time with timezone') from exc
    return stamp.astimezone(timezone.utc).isoformat(timespec='seconds')


def pid_value(value, parent=False):
    if type(value) is not int or not (0 if parent else 1) <= value <= 2147483647:
        raise ResourceError('invalid process identity')
    return value


def process_row(row):
    if not isinstance(row, dict): raise ResourceError('invalid process row')
    pid, ppid = pid_value(row.get('pid')), pid_value(row.get('ppid'), parent=True)
    command = row.get('command')
    if not isinstance(command, str) or len(command) > 4096:
        raise ResourceError('invalid executable name')
    cpu, rss = row.get('cpu_percent'), row.get('rss_kib')
    if cpu is not None and (type(cpu) not in (int, float) or cpu > sys.float_info.max or not math.isfinite(cpu) or cpu < 0):
        raise ResourceError('CPU must be a finite non-negative percentage or null')
    if rss is not None and (type(rss) is not int or not 0 <= rss <= 9223372036854775807):
        raise ResourceError('RSS must be a non-negative KiB integer or null')
    return {'pid': pid, 'ppid': ppid, 'started_at': utc(row.get('started_at')),
            'command': command, 'cpu_percent': cpu, 'rss_kib': rss}


def validate_graph(processes):
    done = set()
    for pid in processes:
        chain = set(); current = pid
        while current in processes and current not in done:
            if current in chain: raise ResourceError('process source contains an ancestry cycle')
            chain.add(current); current = processes[current]['ppid']
        done.update(chain)


def parse_packet(packet):
    if not isinstance(packet, dict) or packet.get('schema') != PROCESS_SCHEMA or packet.get('pid_scope') != 'local' or not isinstance(packet.get('processes'), list) or len(packet['processes']) > MAX_PROCESSES:
        raise ResourceError('invalid local process snapshot schema')
    rows = {}
    for raw in packet['processes']:
        row = process_row(raw)
        if row['pid'] in rows: raise ResourceError('process PIDs must be unique')
        rows[row['pid']] = row
    validate_graph(rows)
    basis, coverage = packet.get('cpu_basis'), packet.get('coverage')
    if not all(isinstance(v, str) and v.strip() and len(v) <= 500 for v in (basis, coverage)):
        raise ResourceError('process source must describe CPU basis and coverage')
    return {'observed_at': utc(packet.get('observed_at')), 'processes': rows,
            'cpu_basis': basis, 'coverage': coverage, 'warnings': []}


def parse_ps(output):
    rows = {}; skipped = 0
    for line in output.decode('utf-8', errors='replace').splitlines():
        if not line.strip(): continue
        fields = line.split(None, 9)
        try:
            if len(fields) < 9: raise ValueError()
            started = datetime.strptime(' '.join(fields[4:9]), '%a %b %d %H:%M:%S %Y').replace(tzinfo=timezone.utc).isoformat()
            row = process_row({'pid': int(fields[0]), 'ppid': int(fields[1]),
                               'cpu_percent': None if fields[2] == '-' else float(fields[2]),
                               'rss_kib': None if fields[3] == '-' else int(fields[3]),
                               'started_at': started, 'command': fields[9] if len(fields) == 10 else ''})
        except (ValueError, ResourceError):
            skipped += 1; continue
        if row['pid'] in rows: raise ResourceError('ps returned duplicate process identities')
        rows[row['pid']] = row
        if len(rows) > MAX_PROCESSES: raise ResourceError('process snapshot exceeds 20000 rows')
    validate_graph(rows)
    return rows, skipped


def native_snapshot(pids=None):
    env = dict(os.environ, LC_ALL='C', TZ='UTC')
    for name in ('PS_FORMAT', 'PS_PERSONALITY', 'CMD_ENV', 'I_WANT_A_BROKEN_PS'):
        env.pop(name, None)
    selection = ['-p', ','.join(str(p) for p in pids)] if pids else ['-A']
    code, data, _ = execute(['ps', '-ww', *selection, '-o', PS_FORMAT], limit=PROCESS_LIMIT, env=env)
    if code and not (pids and code == 1 and not data):
        raise ResourceError('ps snapshot failed')
    rows, skipped = parse_ps(data)
    return {'observed_at': datetime.now(timezone.utc).isoformat(timespec='seconds'),
            'processes': rows, 'cpu_basis': CPU_BASIS.get(os.uname().sysname, 'unsupported platform'),
            'coverage': 'visible ps rows; permission and exit races may omit processes',
            'warnings': [str(skipped) + ' malformed/inaccessible ps rows skipped'] if skipped else []}


def roots_for(pane=None, session=None, pid=None):
    if pid is not None:
        return [{'id': 'pid:' + str(pid_value(pid)), 'pid': pid, 'label': 'PID ' + str(pid), 'appearances': []}], []
    if pane and not re.fullmatch(r'%\d+', pane): raise ResourceError('use a stable pane ID such as %3')
    fields = ('pane_id','pane_pid','pane_dead','session_name','window_index','pane_index')
    fmt = '\x1f'.join('#{' + f + '}' for f in fields)
    selection = ['-t', pane] if pane else ['-s', '-t', '=' + session] if session else ['-a']
    code, data, _ = execute(['tmux','list-panes',*selection,'-F',fmt])
    if code: raise ResourceError('tmux inventory unavailable; use --pid for standalone process inspection')
    roots = {}; warnings = []
    for line in data.decode('utf-8', errors='replace').splitlines():
        parts = line.split('\x1f')
        if len(parts) != 6 or not re.fullmatch(r'%\d+', parts[0]) or not parts[1].isdigit():
            warnings.append('malformed pane metadata ignored'); continue
        identity, process, dead, name, window, index = parts
        if pane and identity != pane: continue
        if dead != '0': continue
        process = pid_value(int(process))
        label = name + ':' + window + '.' + index
        if identity not in roots:
            roots[identity] = {'id': identity, 'pid': process, 'label': label, 'appearances': [label]}
        else:
            roots[identity]['appearances'].append(label)
            if roots[identity]['pid'] != process: roots[identity]['changed'] = True
    return list(roots.values()), warnings


def total(rows, key):
    values = [row[key] for row in rows if row[key] is not None]
    if len(values) != len(rows) or not rows: return None
    value = sum(values)
    return value if type(value) is int or math.isfinite(value) else None


def attribute(roots, snapshot, verification, current_roots):
    processes = snapshot['processes']; validate_graph(processes)
    counts = Counter(r['pid'] for r in roots)
    current = {r['id']: None if r.get('changed') else r['pid'] for r in current_roots}
    result = []; owners = {}; grouped = {}
    for root in roots:
        pid = root['pid']; row = processes.get(pid); verified = verification.get(pid)
        status = 'observed'
        if counts[pid] > 1: status = 'duplicate_root'
        elif root.get('changed') or current.get(root['id']) != pid: status = 'pane_changed'
        elif row is None or verified is None: status = 'root_unavailable'
        elif row['started_at'] != verified['started_at']: status = 'root_changed'
        owners[pid] = (root['id'], 0) if status == 'observed' else (None, 0)
        grouped[root['id']] = []
        result.append(dict(root, attribution=status))
    # Nearest-root assignment prevents linked/nested pane double counting.
    for pid in processes:
        chain = []; current_pid = pid
        while current_pid not in owners and current_pid in processes:
            chain.append(current_pid); current_pid = processes[current_pid]['ppid']
        owner, depth = owners.get(current_pid, (None, 0))
        for item in reversed(chain):
            depth += 1; owners[item] = (owner, depth)
        if owner:
            row = dict(processes[pid], depth=owners[pid][1]); grouped[owner].append(row)
    assigned = set()
    for root in result:
        rows = sorted(grouped[root['id']], key=lambda r: (r['depth'], r['pid']))
        assigned.update(r['pid'] for r in rows)
        root.update(processes=rows, process_count=len(rows), cpu_percent_sum=total(rows,'cpu_percent'),
                    rss_kib_sum=total(rows,'rss_kib'), cpu_known_count=sum(r['cpu_percent'] is not None for r in rows),
                    rss_known_count=sum(r['rss_kib'] is not None for r in rows))
    return result, len(processes) - len(assigned)


def collect(pane=None, session=None, pid=None, process_command=None):
    if os.uname().sysname not in CPU_BASIS: raise ResourceError('supported native platforms are macOS and Linux/WSL')
    roots, warnings = roots_for(pane, session, pid)
    snapshot = {'observed_at': datetime.now(timezone.utc).isoformat(timespec='seconds'), 'processes': {},
                'cpu_basis': 'unknown', 'coverage': 'process source unavailable', 'warnings': []}
    current = roots; verification = {}
    source = 'command' if process_command else 'ps'
    try:
        if process_command:
            request = {'schema': REQUEST_SCHEMA, 'pid_scope': 'local',
                       'roots': [{'id':r['id'],'pid':r['pid']} for r in roots],
                       'identity_basis': 'UTC ps lstart normalized to ISO UTC seconds'}
            code, data, _ = execute(command_argv(process_command), json.dumps(request).encode(), limit=PROCESS_LIMIT, timeout=2)
            if code: raise ResourceError('configured process reader failed')
            snapshot = parse_packet(json.loads(data))
        else:
            snapshot = native_snapshot()
        if roots:
            current, notes = roots_for(pane, session, pid); warnings.extend(notes)
            verification = native_snapshot(sorted({r['pid'] for r in roots}))['processes']
    except (ResourceError, OSError, ValueError) as exc:
        warnings.append(str(exc))
    warnings.extend(snapshot['warnings'])
    rows, unassigned = attribute(roots, snapshot, verification, current)
    age = int((datetime.now(timezone.utc)-datetime.fromisoformat(snapshot['observed_at'])).total_seconds())
    if age < 0: warnings.append('process source timestamp is in the future; age unknown')
    return {'schema': REPORT_SCHEMA, 'platform': os.uname().sysname, 'source': source,
            'observed_at': snapshot['observed_at'], 'source_age_seconds': age if age >= 0 else None,
            'cpu_basis': snapshot['cpu_basis'], 'coverage': snapshot['coverage'], 'roots': rows,
            'unattributed_visible_processes': unassigned, 'warnings': warnings, 'limits': LIMITS}


def ordered(report, sort):
    key = 'cpu_percent_sum' if sort == 'cpu' else 'rss_kib_sum'
    return sorted(report['roots'], key=lambda r:(r[key] is None, -(r[key] or 0),r['id']))


def metric(value, unit):
    return 'unknown' if value is None else (f'{value:.1f}%' if unit == 'cpu' else f'{value/1024:.1f} MiB')


def root_line(row):
    return inline(f'{row["label"]} [{row["id"]}] | CPU sum {metric(row["cpu_percent_sum"],"cpu")} | RSS sum {metric(row["rss_kib_sum"],"rss")} | {row["process_count"]} observed | {row["attribution"]}')


def render(report, sort='cpu'):
    lines = [f'Resource observations: {report["platform"]} | {report["source"]} | {report["observed_at"]} | age {report["source_age_seconds"]}s',
             'CPU basis: ' + inline(report['cpu_basis']), 'Coverage: ' + inline(report['coverage']),
             'RSS sums are not unique physical memory; process ancestry is not ownership.']
    lines.extend('Warning: ' + inline(w) for w in report['warnings'])
    lines.extend(root_line(row) for row in ordered(report,sort))
    if not report['roots']: lines.append('No live pane roots observed.')
    return '\n'.join(lines)


def tree(row):
    lines = [root_line(row), 'Observed PID/PPID ancestry; executable names only, no command arguments.',
             f'Metric coverage: CPU {row["cpu_known_count"]}/{row["process_count"]}; RSS {row["rss_known_count"]}/{row["process_count"]}.']
    for process in row['processes']:
        lines.append('  '*min(process['depth'],30) + inline(f'{process["pid"]} (parent {process["ppid"]}) | {metric(process["cpu_percent"],"cpu")} | {metric(process["rss_kib"],"rss")} | {process["command"] or "name unknown"}'))
    return '\n'.join(lines)


def view(pane, session, pid, command, sort):
    report = collect(pane,session,pid,command); index = 0
    while True:
        rows = ordered(report,sort)
        print('\033[H\033[2J' + '\n'.join(render(report,sort).splitlines()[:4]),flush=True)
        for warning in report['warnings']:print('Warning: '+inline(warning))
        start = max(0,index-4)
        for number in range(start,min(len(rows),start+9)):
            print(('> ' if number==index else '  ')+root_line(rows[number]))
        if not rows: print('No live pane roots observed.')
        print('\nn/p: select | v: process tree | c: CPU sort | m: RSS sort | r: refresh | q/Esc: close',flush=True)
        key = keypress()
        if key in ('q','\x1b',''):return
        if key == 'r':
            prior = rows[index]['id'] if rows else None
            report = collect(pane,session,pid,command); rows = ordered(report,sort)
            index = next((i for i,r in enumerate(rows) if r['id']==prior),0)
        elif key in ('c','m'):sort = 'cpu' if key=='c' else 'rss'; index=0
        elif rows and key in ('n','p'):index=(index+(1 if key=='n' else -1))%len(rows)
        elif rows and key=='v':page(tree(rows[index])+'\n\n'+'\n'.join(report['limits']))


def main(argv=None):
    parser = argparse.ArgumentParser(prog='agent-resources',description=__doc__)
    parser.add_argument('command',nargs='?',choices=('show','view'),default='show')
    target = parser.add_mutually_exclusive_group()
    target.add_argument('--pane');target.add_argument('--session');target.add_argument('--pid',type=int)
    parser.add_argument('--json',action='store_true')
    parser.add_argument('--sort',choices=('cpu','rss'),default='cpu')
    parser.add_argument('--process-command',metavar='ARGV_JSON',help='optional local-PID process snapshot reader')
    args = parser.parse_args(argv)
    if args.json and args.command!='show':parser.error('--json is available with show')
    try:
        command = args.process_command if args.process_command is not None else tmux_option('@agent-resources-process-command')
        if args.command=='view':view(args.pane,args.session,args.pid,command,args.sort)
        else:
            report = collect(args.pane,args.session,args.pid,command)
            print(json.dumps(report,ensure_ascii=True,allow_nan=False) if args.json else render(report,args.sort))
        return 0
    except KeyboardInterrupt:return 130
    except (ResourceError,OSError,ValueError) as exc:
        print('agent-resources: '+inline(str(exc)),file=sys.stderr);return 1


if __name__=='__main__':raise SystemExit(main())

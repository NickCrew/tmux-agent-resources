"""Native macOS/Linux process families and private tmux; no daily-server actions."""
from __future__ import annotations
import fcntl
import json
import os
from pathlib import Path
import pty
import select
import shlex
import shutil
import signal
import struct
import subprocess
import sys
import tempfile
import termios
import time
import unittest

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'scripts'))
import resources as r
CLI=ROOT/'scripts/agent-resources'
FIXTURE=ROOT/'tests/fixtures/process_tree.py'


class NativeResources(unittest.TestCase):
    def setUp(self):
        parent=Path.home()/'tmp';parent.mkdir(exist_ok=True)
        self.temp=tempfile.TemporaryDirectory(prefix='ar-',dir=str(parent));self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);self.env=dict(os.environ);self.env.pop('TMUX',None)

    def process_fixture(self):
        path=self.root/'pids.json'
        child=subprocess.Popen([sys.executable,str(FIXTURE),str(path)],start_new_session=True)
        def cleanup():
            try:os.killpg(child.pid,signal.SIGTERM)
            except ProcessLookupError:pass
            child.wait(timeout=3)
        self.addCleanup(cleanup)
        end=time.monotonic()+4
        while not path.exists() and time.monotonic()<end:time.sleep(.02)
        self.assertTrue(path.exists());return json.loads(path.read_text())

    def test_native_child_attribution_excludes_external_helper_and_arguments(self):
        ids=self.process_fixture()
        external=subprocess.Popen([sys.executable,'-c','import time;time.sleep(60)'],start_new_session=True)
        self.addCleanup(lambda:(external.terminate(),external.wait(timeout=3)))
        report=r.collect(pid=ids['root'])
        row=report['roots'][0]
        self.assertEqual('observed',row['attribution'])
        pids={p['pid'] for p in row['processes']}
        self.assertIn(ids['root'],pids);self.assertIn(ids['child'],pids);self.assertNotIn(external.pid,pids)
        self.assertGreater(row['rss_kib_sum'],0)
        self.assertNotIn('private-fixture-argument',json.dumps(report))
        self.assertEqual([],report['warnings'])
        print('Native attribution proof:',report['platform'],'root/child detected; external helper excluded; arguments absent.')

    def test_exited_pid_is_unknown_not_zero(self):
        process=subprocess.Popen([sys.executable,'-c','pass']);process.wait(timeout=3)
        report=r.collect(pid=process.pid)
        self.assertEqual('root_unavailable',report['roots'][0]['attribution'])
        self.assertIsNone(report['roots'][0]['rss_kib_sum'])

    def test_custom_snapshot_and_failed_reader_keep_root_metadata(self):
        ids=self.process_fixture();native=r.native_snapshot()
        packet={'schema':r.PROCESS_SCHEMA,'pid_scope':'local','observed_at':native['observed_at'],
                'cpu_basis':'custom source '+native['cpu_basis'],'coverage':'synthetic adapter from native visible rows',
                'processes':list(native['processes'].values())}
        path=self.root/'snapshot.json';path.write_text(json.dumps(packet))
        command=json.dumps([sys.executable,'-c','import sys;sys.stdout.write(open(sys.argv[1]).read())',str(path)])
        report=r.collect(pid=ids['root'],process_command=command)
        self.assertEqual('command',report['source']);self.assertEqual('observed',report['roots'][0]['attribution'])
        degraded=r.collect(pid=ids['root'],process_command='["/no/such/reader"]')
        self.assertEqual(ids['root'],degraded['roots'][0]['pid']);self.assertTrue(degraded['warnings'])
        self.assertIsNone(degraded['roots'][0]['cpu_percent_sum'])

    def start_tmux(self):
        if not shutil.which('tmux'):self.skipTest('tmux required')
        self.socket=str(self.root/'socket');self.tmux=['tmux','-S',self.socket]
        subprocess.run(self.tmux+['-f','/dev/null','new-session','-d','-s','resources','-n','fixture','/bin/sh'],check=True)
        self.addCleanup(lambda:subprocess.run(self.tmux+['kill-server'],capture_output=True))
        self.tmux_env=dict(self.env,TMUX=self.socket+',0,0',TERM='xterm-256color')
        return subprocess.check_output(self.tmux+['display-message','-p','#{pane_id}'],text=True).strip()

    def report(self,*args):
        return json.loads(subprocess.check_output([str(CLI),'show','--json',*args],env=self.tmux_env,text=True))

    def test_linked_pane_appearances_count_once_and_exact_session_scope(self):
        pane=self.start_tmux()
        subprocess.run(self.tmux+['new-session','-d','-s','linked','/bin/sh'],check=True)
        subprocess.run(self.tmux+['link-window','-s','=resources:fixture','-t','=linked:'],check=True)
        report=self.report()
        row=next(row for row in report['roots'] if row['id']==pane)
        self.assertEqual(2,len(row['appearances']))
        self.assertEqual(1,len([x for x in report['roots'] if x['id']==pane]))
        scoped=self.report('--session','resources')
        self.assertEqual([pane],[x['id'] for x in scoped['roots']])
        one=self.report('--pane',pane);self.assertEqual([pane],[x['id'] for x in one['roots']])

    def test_plugin_keeps_unconfigured_keys_formats_and_other_command_exports(self):
        self.start_tmux()
        subprocess.run(self.tmux+['bind-key','M-r','display-message','user-key'],check=True)
        subprocess.run(self.tmux+['set-option','-g','@agent_handoff_command','handoff-owned'],check=True)
        before=subprocess.check_output(self.tmux+['show-option','-gv','window-status-format'])
        for _ in range(2):subprocess.run([str(ROOT/'agent-resources.tmux')],env=self.tmux_env,check=True)
        self.assertIn(b'user-key',subprocess.check_output(self.tmux+['list-keys','-T','prefix','M-r']))
        self.assertEqual(before,subprocess.check_output(self.tmux+['show-option','-gv','window-status-format']))
        self.assertEqual(b'handoff-owned\n',subprocess.check_output(self.tmux+['show-option','-gqv','@agent_handoff_command']))

    def test_native_popup_sort_tree_refresh_and_cancel_leave_target_alive(self):
        pane=self.start_tmux()
        pidfile=self.root/'pane-pids.json'
        command='exec '+shlex.join([sys.executable,str(FIXTURE),str(pidfile)])
        subprocess.run(self.tmux+['respawn-pane','-k','-t',pane,command],check=True)
        end=time.monotonic()+4
        while not pidfile.exists() and time.monotonic()<end:time.sleep(.02)
        self.assertTrue(pidfile.exists());ids=json.loads(pidfile.read_text())
        self.addCleanup(lambda:self.stop_fixture(ids))
        for key,value in [('prefix','C-a'),('@agent-resources-key','M-r')]:subprocess.run(self.tmux+['set-option','-g',key,value],check=True)
        subprocess.run([str(ROOT/'agent-resources.tmux')],env=self.tmux_env,check=True)
        master,slave=pty.openpty();fcntl.ioctl(slave,termios.TIOCSWINSZ,struct.pack('HHHH',40,170,0,0))
        def terminal():os.setsid();fcntl.ioctl(0,termios.TIOCSCTTY,0)
        client=subprocess.Popen(self.tmux+['attach','-t','=resources'],stdin=slave,stdout=slave,stderr=slave,env=dict(self.env,TERM='xterm-256color'),preexec_fn=terminal)
        output=bytearray();offset=0
        def waitfor(needle):
            nonlocal offset
            end=time.monotonic()+6
            while time.monotonic()<end:
                found=output.find(needle,offset)
                if found>=0:offset=found+len(needle);return
                if select.select([master],[],[],.05)[0]:output.extend(os.read(master,65536))
            self.fail('Missing terminal text '+repr(needle)+': '+repr(bytes(output[-800:])))
        try:
            end=time.monotonic()+5
            while not subprocess.check_output(self.tmux+['list-clients','-F','#{client_name}']).strip() and time.monotonic()<end:time.sleep(.03)
            os.write(master,b'\x01\x1br');waitfor(b'q/Esc: close')
            os.write(master,b'm');waitfor(b'q/Esc: close')
            os.write(master,b'v');waitfor(b'Metric coverage:');waitfor(b'q/Esc: close')
            os.write(master,b'r');waitfor(b'q/Esc: close')
            os.write(master,b'\x1b');waitfor(b'[resources')
            os.kill(ids['root'],0);os.kill(ids['child'],0)
            self.assertEqual(pane,subprocess.check_output(self.tmux+['display-message','-p','#{pane_id}'],text=True).strip())
        finally:
            subprocess.run(self.tmux+['kill-server'],capture_output=True);client.terminate()
            end=time.monotonic()+2
            while client.poll() is None and time.monotonic()<end:
                if select.select([master],[],[],.05)[0]:
                    try:os.read(master,65536)
                    except OSError:break
            if client.poll() is None:client.kill()
            client.wait(timeout=2);os.close(master);os.close(slave)

    def stop_fixture(self,ids):
        # Only the explicitly created fixture PIDs, never inventory-discovered work.
        for pid in (ids['child'],ids['root']):
            try:os.kill(pid,signal.SIGTERM)
            except ProcessLookupError:pass


if __name__=='__main__':unittest.main()

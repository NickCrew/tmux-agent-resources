"""A bounded parent/child fixture. All descendants stay in its owned process group."""
import json
from pathlib import Path
import subprocess
import sys
import time

child = subprocess.Popen([sys.executable, '-c', 'import time; allocation=bytearray(8*1024*1024); time.sleep(60)',
                          'private-fixture-argument-not-a-name'])
Path(sys.argv[1]).write_text(json.dumps({'root': __import__('os').getpid(), 'child': child.pid}))
time.sleep(60)

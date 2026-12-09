"""Bounded adapters and terminal interaction, copied from the collection pattern."""
from __future__ import annotations
import json
import os
from pathlib import Path
import selectors
import shutil
import signal
import subprocess
import tempfile
import termios
import time
import tty
from typing import List, Optional

PROVIDER_LIMIT = 131072

class ResourceError(Exception):
    pass


def text(data: bytes) -> str:
    return data.decode("utf-8", errors="replace").removesuffix("\n")


def visible(text: str) -> str:
    return "".join(c if c.isprintable() or c in "\n\t" else "?" for c in text)


def inline(value: str) -> str:
    return "".join(c if c.isprintable() else c.encode("unicode_escape").decode("ascii") for c in value)


def execute(argv: List[str], payload: bytes = b"", limit: int = PROVIDER_LIMIT,
            timeout: float = 5.0, truncate: bool = False, cwd: Optional[str] = None, env: Optional[dict] = None):
    """Bound bytes and time, including a descendant retaining an adapter's pipe."""
    if len(payload) > PROVIDER_LIMIT:
        raise ResourceError("command input exceeds 128 KiB")
    scratch = Path.home() / "tmp"
    scratch.mkdir(exist_ok=True)
    with tempfile.TemporaryFile(dir=str(scratch)) as input_file:
        input_file.write(payload)
        input_file.seek(0)
        try:
            child = subprocess.Popen(argv, stdin=input_file, stdout=subprocess.PIPE,
                                     stderr=subprocess.PIPE, start_new_session=True, cwd=cwd, env=env)
        except OSError as exc:
            raise ResourceError("command executable unavailable") from exc
        output = bytearray()
        total = 0
        clipped = False
        deadline = time.monotonic() + timeout
        try:
            with selectors.DefaultSelector() as selector:
                selector.register(child.stdout, selectors.EVENT_READ, True)
                selector.register(child.stderr, selectors.EVENT_READ, False)
                while selector.get_map():
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        raise ResourceError("command timed out")
                    for key, _ in selector.select(min(.1, remaining)):
                        chunk = os.read(key.fileobj.fileno(), 8192)
                        if not chunk:
                            selector.unregister(key.fileobj)
                            continue
                        total += len(chunk)
                        if key.data:
                            output.extend(chunk[:max(0, limit - len(output))])
                        if total > limit:
                            if not truncate:
                                raise ResourceError("command output exceeds limit")
                            clipped = True
                            break
                    if clipped:
                        break
            if not clipped:
                try:
                    code = child.wait(timeout=max(.001, deadline - time.monotonic()))
                except subprocess.TimeoutExpired as exc:
                    raise ResourceError("command timed out") from exc
            else:
                code = 0
            return code, bytes(output), clipped
        finally:
            if child.returncode is None:
                try:
                    os.killpg(child.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                child.wait()
            child.stdout.close()
            child.stderr.close()


def command_argv(raw: str) -> List[str]:
    try:
        value = json.loads(raw)
    except ValueError as exc:
        raise ResourceError("command must be a JSON argument array") from exc
    if not isinstance(value, list) or not 1 <= len(value) <= 32 or any(
        not isinstance(item, str) or not item or len(item) > 4096 or "\0" in item for item in value
    ):
        raise ResourceError("command needs 1 to 32 non-empty string arguments")
    return value


def tmux_option(name: str) -> Optional[str]:
    if not os.environ.get("TMUX") or not shutil.which("tmux"):
        return None
    code, output, _ = execute(["tmux", "show-option", "-gqv", name])
    return text(output) if not code else None


def keypress():
    with open("/dev/tty", "rb", buffering=0) as terminal:
        before = termios.tcgetattr(terminal.fileno())
        try:
            tty.setcbreak(terminal.fileno(), termios.TCSANOW)
            return terminal.read(1).decode("ascii", errors="ignore").lower()
        finally:
            termios.tcsetattr(terminal.fileno(), termios.TCSADRAIN, before)


def page(content):
    if shutil.which("less"):
        env = dict(os.environ, LESS="", LESSSECURE="1", LESSHISTFILE="/dev/null")
        env.pop("LESSOPEN", None)
        env.pop("LESSCLOSE", None)
        subprocess.run(["less", "-FRX"], input=content, text=True, env=env, check=False)
    else:
        print(content + "\nPress a key to return.", flush=True)
        keypress()

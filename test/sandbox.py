"""A home, a project, and editors and sessions of zunk in them that share nothing with those of the user."""

import fcntl
import json
import os
import pty
import select
import struct
import subprocess
import termios
import threading
import time
from pathlib import Path

PATIENCE = 8


def wait_for(what, found, seconds=PATIENCE):
    """Ask again and again until there is an answer that counts as true."""
    until = time.monotonic() + seconds
    while True:
        got = found()
        if got:
            return got
        if time.monotonic() > until:
            raise AssertionError(f"waited for {what} in vain")
        time.sleep(0.02)


class Sandbox:
    """The folders everything runs in. No path or variable of the user's reaches what is started here."""

    def __init__(self, root, zunk, mide):
        self.root = Path(root).resolve()
        self.zunk_program = zunk
        self.mide_program = mide
        self.home = self.root / "home"
        self.project = self.root / "project"
        self.run_folder = self.root / "run"
        for folder in (self.home / ".zunk", self.home / ".config/mide", self.project, self.run_folder):
            folder.mkdir(parents=True)
        self.run_folder.chmod(0o700)

        programs = self.root / "bin"
        programs.mkdir()
        (programs / "mide").symlink_to(mide)
        (programs / "zunk").symlink_to(zunk)
        self.env = {
            "HOME": str(self.home),
            "PATH": f"{programs}:/usr/bin:/bin",
            "SHELL": "/bin/sh",
            "TERM": "xterm-256color",
            "LANG": "C.UTF-8",
            "XDG_CONFIG_HOME": str(self.home / ".config"),
            "XDG_STATE_HOME": str(self.home / ".local/state"),
            "XDG_DATA_HOME": str(self.home / ".local/share"),
            "XDG_CACHE_HOME": str(self.home / ".cache"),
            "XDG_RUNTIME_DIR": str(self.run_folder),
        }

    def zunk(self, *args, text=""):
        """Run a command of zunk in the project and return what it printed."""
        done = subprocess.run(
            [self.zunk_program, "-C", str(self.project), *args],
            env=self.env, input=text, capture_output=True, text=True, timeout=30,
        )
        said = done.stdout + done.stderr
        if done.returncode != 0:
            raise AssertionError(f"zunk {args} failed:\n{said}")
        return said

    def approve(self):
        """Approve the extensions, which can take more than one round."""
        for _ in range(4):
            if "nothing to approve" in self.zunk("approve", text="y\n" * 10).lower():
                return
        raise AssertionError("the extensions stay unapproved")

    def entries(self):
        """Read the journal of the newest session."""
        files = list((self.project / ".zunk/session").glob("*.jsonl"))
        if not files:
            return []
        newest = max(files, key=lambda file: file.stat().st_mtime_ns)

        # what is behind the last end of a line is still being written
        whole = newest.read_text().rpartition("\n")[0]
        return [json.loads(line) for line in whole.splitlines() if line.strip()]


class Editor:
    """A mide in a terminal of its own, and the hands of its user."""

    def __init__(self, box, folder, *files):
        self.box = box
        self.program, end = pty.openpty()
        fcntl.ioctl(end, termios.TIOCSWINSZ, struct.pack("HHHH", 40, 140, 0, 0))
        self.process = subprocess.Popen(
            [box.mide_program, "-n", str(folder)], cwd=folder, env=box.env,
            stdin=end, stdout=end, stderr=end, start_new_session=True,
        )
        os.close(end)
        threading.Thread(target=self.drain, daemon=True).start()

        # nothing is sent before it is certain that only this one is there to answer
        self.last = 0
        self.mcp = subprocess.Popen(
            [box.mide_program, "mcp"], cwd=folder, env=box.env, text=True,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        )
        self.request("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "test"}})
        mine = f"instance {self.process.pid}  "
        listed = wait_for("mide", lambda: mine in (said := self.call("instances")) and said)
        for line in listed.splitlines():
            if str(box.root) not in line:
                raise SystemExit(f"stopped: an editor that is not of this test can be reached: {line}")
        for file in files:
            self.call("open", path=str(file), keep=True)

    def drain(self):
        """Read what it draws, as a terminal does."""
        try:
            while select.select([self.program], [], [])[0]:
                if not os.read(self.program, 65536):
                    return
        except OSError:
            pass

    def request(self, method, params):
        """Send a request to `mide mcp` and return the result."""
        self.last += 1
        self.mcp.stdin.write(json.dumps({"jsonrpc": "2.0", "id": self.last, "method": method, "params": params}) + "\n")
        self.mcp.stdin.flush()
        while True:
            message = json.loads(self.mcp.stdout.readline())
            if message.get("id") == self.last:
                return message["result"]

    def call(self, tool, **input):
        """Call one of its tools and return what it says."""
        if tool != "instances":
            input["instance"] = self.process.pid
        result = self.request("tools/call", {"name": tool, "arguments": input})
        said = "\n".join(item["text"] for item in result["content"])
        if result.get("isError"):
            raise AssertionError(f"mide {tool}: {said}")
        return said

    def state(self):
        """What it holds."""
        return json.loads(self.call("state"))

    def document(self, name):
        """What state has of a document."""
        return next(one for one in self.state()["docs"] if one["path"] == name)

    def text(self, name):
        """The text of a document as it holds it."""
        lines = self.call("read", path=name).splitlines()[1:]
        return "\n".join(line.split("\t", 1)[1] for line in lines)

    def agent(self, name="zunk"):
        """Where the cursor of an agent is, as path:line."""
        for one in self.state()["agents"]:
            if one.get("name") == name and "path" in one:
                return f"{one['path']}:{one['line']}"
        return ""

    def close(self):
        """End it, as when its user closes it."""
        self.mcp.stdin.close()
        self.mcp.wait(5)
        self.process.terminate()
        self.process.wait(5)
        os.close(self.program)


class Session:
    """A zunk on the project, in the terminal of an editor that has another folder open."""

    def __init__(self, box, host):
        self.box = box
        self.host = host
        host.call("run", command="view.terminal", screen=False)
        host.call("type", text=f"zunk -C {box.project}\n", screen=False)
        self.see("Ask anything")

    def see(self, text):
        """Wait for a text on the screen."""
        wait_for(f'"{text}" on the screen', lambda: text in self.host.call("screen"))

    def press(self, *keys):
        """Press keys in it."""
        self.host.call("keys", keys=list(keys), screen=False)

    def begin(self, *steps):
        """Send what the scripted model is to do. Return where the journal was."""
        before = len(self.box.entries())
        self.host.call("paste", text=json.dumps(steps), screen=False)
        self.press("enter")
        return before

    def end(self, before):
        """Wait for the end of a turn. Return the entries since it began. One that failed proves nothing."""
        def ends():
            return [one for one in self.box.entries()[before:] if one["kind"] == "turn.end"]

        ended = wait_for("the end of the turn", ends, 20)[0]["data"]
        if ended["ended"] != "done":
            raise AssertionError(f"the turn failed: {ended}")
        return self.box.entries()[before:]

    def turn(self, *steps):
        """Have the model take a turn and return the entries of it."""
        return self.end(self.begin(*steps))

    def rest(self):
        """Wait until every turn has ended, also one that an agent's message began."""
        def is_still():
            kinds = [one["kind"] for one in self.box.entries()]
            return kinds.count("turn.start") == kinds.count("turn.end")

        time.sleep(0.3)
        wait_for("the turns to end", is_still)

    def agree(self):
        """Give a question its first answer, which zunk takes no sooner than one can have read it."""
        time.sleep(1)
        self.press("down", "enter")

    def undo(self):
        """Undo the last turn, and drop the prompt of it that is put back to be sent again."""
        before = len(self.box.entries())
        self.host.call("type", text="/undo\n", screen=False)
        wait_for("the undo", lambda: any(one["kind"] == "undo" for one in self.box.entries()[before:]))
        self.see("[[[")
        self.press("ctrl+c")
        self.see("Ask anything")
        return before

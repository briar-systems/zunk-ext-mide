"""Tries the extension with a real zunk and real editors, all in a folder of their own, and a scripted model."""

import json
import os
import signal
import sys
import tempfile
import time
from pathlib import Path

from sandbox import Editor, Sandbox, Session, wait_for

HERE = Path(__file__).resolve().parent
TEXT = "one\ntwo\nthree\nfour\n"


def check(what, holds, got=""):
    """Stop unless something holds."""
    if not holds:
        raise AssertionError(f"{what}\n{got}")
    print(f"  ok  {what}")


def asked(entries):
    """The requests to the model."""
    return [one["data"] for one in entries if one["kind"] == "model.asked"]


def has_tool(request, name="mide"):
    """Whether a request offers the tool of the extension."""
    return any(tool["name"] == name for tool in request["tools"])


def places(entries):
    """What the model was told of where the user is."""
    return [one["data"]["text"] for one in entries if one["kind"] == "message" and one["by"] == "mide"]


def results(entries):
    """What the tools said."""
    return [one["data"]["text"] for one in entries if one["kind"] == "message" and one["data"]["role"] == "tool"]


def notes(entries):
    """What the extension told the user."""
    return [one["data"]["text"] for one in entries if one["kind"] == "note" and one["by"] == "mide"]


def verify(box):
    file = box.project / "a.txt"
    file.write_text(TEXT)
    (box.project / "b.txt").write_text("alpha\nbeta\n")
    read = ["read", {"path": "a.txt"}]

    print("without mide")
    host = Editor(box, box.root / "other")
    zunk = Session(box, host)
    first = zunk.turn([read])
    second = zunk.turn([read])
    offered = any(has_tool(request, name) for request in asked(first + second) for name in ("mide", "mide_call"))
    check("neither tool is offered, and the model is told nothing", not offered and not places(first + second))
    check("zunk's own tools work", results(first + second) == [TEXT.strip()] * 2, results(first + second))
    check("how to turn it on is said once", len(notes(first + second)) == 1 and "MCP: Turn On" in notes(first)[0], notes(first + second))

    print("where the user is")
    editor = Editor(box, box.project, file)
    editor.call("keys", keys=["down", "shift+down", "shift+right"], screen=False)
    got = zunk.turn([read], [read])
    check("the selection reaches the model with the first request", "a.txt:3:2, selected 2:1 to 3:2" in places(got)[0] and "\ntwo\nt\n" in places(got)[0], places(got))
    check("the tool is offered from then on", all(map(has_tool, asked(got))))
    check("it is told once while it stays the same", len(places(got)) == 1 and not places(zunk.turn([read])))
    check("the agent is where it reads", editor.agent() == "a.txt:1", editor.agent())
    editor.call("run", command="view.terminal", screen=False)
    editor.call("cursor", path="a.txt", line=1)
    got = zunk.turn([["mide", {"do": "user"}]])
    check("it is known too while the keyboard is in a terminal", "a.txt:3:2, selected" in results(got)[0], results(got))
    editor.call("open", path="a.txt", line=1, keep=True)

    print("working in the editor")
    query = ["mide", {"do": "tools"}]
    got = zunk.turn([query], [["mide", {"do": "tools", "tool": "replace"}]])
    listed, described = results(got)
    check("the native tools and their arguments come on request", "replace" in listed and "instances" not in listed and '"version"' in described and '"instance"' not in described, [listed, described])
    check("the call tool is offered too", has_tool(asked(got)[0], "mide_call"))
    start = zunk.begin([["mide_call", {"tool": "read", "arguments": {"path": "a.txt", "count": 2}}]])
    zunk.see("Allow mide_call?")
    zunk.agree()
    said = results(zunk.end(start))[0]
    check("the chosen editor answers, with the source marked", "from mide, not the user or zunk" in said and "two" in said and "three" not in said, said)

    start = zunk.begin([["mide_call", {"tool": "state", "arguments": {"instance": host.process.pid}}]])
    zunk.see("Allow mide_call?")
    zunk.agree()
    said = results(zunk.end(start))[0]
    check("a call cannot switch editors", "always the one with this project open" in said, said)
    start = zunk.begin([["mide_call", {"tool": "shell", "arguments": {"command": "pwd"}}]])
    zunk.see("Allow mide_call?")
    zunk.agree()
    said = results(zunk.end(start))[0]
    check("commands run in the project editor", str(box.project) in said, said)

    print("an edit and its undo")
    zunk.turn([["edit", {"path": "a.txt", "old": "three", "new": "THREE"}]])
    wait_for("the edit in the document", lambda: editor.text("a.txt") == TEXT.replace("three", "THREE"))
    check("an edit shows in the document, which stays saved", not editor.document("a.txt")["unsaved"])
    wait_for("the agent at the edit", lambda: editor.agent() == "a.txt:3")
    zunk.undo()
    wait_for("the undo in the document", lambda: editor.text("a.txt") == TEXT)
    check("/undo restores the file and the document", file.read_text() == TEXT and not editor.document("a.txt")["unsaved"])

    print("unsaved text")
    version = editor.document("a.txt")["version"]
    change = {"path": "a.txt", "version": version, "old": "one", "new": "zone", "save": False}
    start = zunk.begin([["mide_call", {"tool": "replace", "arguments": change}]])
    zunk.see("Allow mide_call?")
    check("the live edit waits for approval", editor.text("a.txt") == TEXT)
    zunk.agree()
    said = results(zunk.end(start))
    check("the edit is in the document alone", editor.text("a.txt") == "z" + TEXT and file.read_text() == TEXT, said)
    editor.call("open", path="a.txt", line=1, col=2, keep=True)
    edit = ["edit", {"path": "a.txt", "old": "two", "new": "TWO"}]
    got = zunk.turn([read], [["mide", {"do": "read", "path": "a.txt"}]], [edit], [["write", {"path": "a.txt", "text": ""}]], [["delete", {"path": "a.txt"}]])
    said = results(got)
    check("the outdated file is not read, and the document is", "unsaved changes" in said[0] and said[1].startswith("zone\ntwo"), said)
    check("nothing changes the file under it", all("unsaved changes" in one for one in said[2:]) and file.read_text() == TEXT and editor.text("a.txt") == "z" + TEXT, said)

    batch = ["edit", {"path": "b.txt", "edits": [{"old": "alpha", "new": "A"}, edit[1]]}]
    said = results(zunk.turn([batch]))
    check("one unsaved document holds back the whole edit", "unsaved changes" in said[0] and file.read_text() == TEXT and (box.project / "b.txt").read_text() == "alpha\nbeta\n", said)

    # the agent is still at work when the user is waited for
    start = zunk.begin([["agent", {"title": "Helper", "task": json.dumps([[["hold", 1.5], edit]])}]], [["mide", {"do": "user", "wait": 30}]])
    wait_for("the agent", lambda: any(one["kind"] == "work.end" for one in box.entries()[start:]), 5)
    said = results(zunk.end(start))
    check("an agent is not held up while the user is waited for", said[1].startswith("Not waited"), said)
    journals = "".join(one.read_text() for one in (box.project / ".zunk").rglob("*.jsonl"))
    check("and is told to leave the file alone", "Leave it as it is" in journals and file.read_text() == TEXT)
    zunk.rest()

    start = zunk.begin([["mide", {"do": "save", "path": "a.txt"}]], [edit])
    zunk.see("Allow mide?")
    check("saving it asks the user", file.read_text() == TEXT)
    zunk.agree()
    zunk.end(start)
    wait_for("the edit in the document", lambda: editor.text("a.txt") == "zone\nTWO\nthree\nfour\n")
    check("once it is saved, an edit keeps it", file.read_text() == "zone\nTWO\nthree\nfour\n")
    editor.call("keys", keys=["Y"], screen=False)
    start = zunk.undo()
    wait_for("a note on the undo", lambda: any("unsaved text in mide" in one for one in notes(box.entries()[start:])))
    check("/undo puts back what the user saved", file.read_text() == "z" + TEXT)
    check("and leaves alone what they have not", editor.text("a.txt") == "zyone\nTWO\nthree\nfour\n", editor.text("a.txt"))

    print("editors that come and go")
    start = zunk.begin([["mide", {"do": "user", "wait": 30}]])
    wait_for("the call", lambda: len(asked(box.entries()[start:])) == 1)
    time.sleep(0.3)
    zunk.press("esc")
    wait_for("the turn to stop", lambda: any(one["kind"] == "turn.end" for one in box.entries()[start:]), 3)
    zunk.rest()
    check("a wait can be stopped, and the editor stays", has_tool(asked(zunk.turn([["mide", {"do": "user"}]]))[-1]))
    start = zunk.begin([["mide", {"do": "user", "wait": 30}]], [["read", {"path": "b.txt"}]])
    wait_for("the call", lambda: len(asked(box.entries()[start:])) == 1)
    time.sleep(0.3)
    editor.close()
    began = time.monotonic()
    got = zunk.end(start)
    check("one that is closed in the middle of a call holds up nothing", time.monotonic() - began < 3 and results(got)[1] == "alpha\nbeta", results(got))
    check("the tool goes with it", not has_tool(asked(got)[-1]))
    editor = Editor(box, box.project, box.project / "b.txt")
    got = zunk.turn([["mide", {"do": "problems"}]])
    check("a new one is found by itself", "b.txt:1:1" in places(got)[0] and results(got) == ["no problems"], results(got))
    os.kill(editor.process.pid, signal.SIGSTOP)
    began = time.monotonic()
    got = zunk.turn([["read", {"path": "b.txt"}]], [["read", {"path": "b.txt"}]])
    took = time.monotonic() - began
    os.kill(editor.process.pid, signal.SIGCONT)
    check("one that does not answer costs a second, once", took < 3 and results(got) == ["alpha\nbeta"] * 2, took)

    editor.close()
    host.close()


def main():
    zunk, mide = sys.argv[1:]
    began = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="zunk-mide-") as root:
        box = Sandbox(root, zunk, mide)
        (box.root / "other").mkdir()
        (box.home / ".config/mide/config.toml").write_text("[mcp]\nenabled = true\n")
        (box.home / ".zunk/zunk.toml").write_text(
            f'[ext]\nmide = "{HERE.parent}"\nscripted = "{HERE / "model"}"\n\n[setting.models]\nmodel = "scripted/steps"\n'
        )
        box.approve()
        verify(box)
    print(f"all checks passed in {time.monotonic() - began:.0f} s")


main()

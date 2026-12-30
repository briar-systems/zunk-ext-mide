# zunk-ext-mide

Connects [zunk](https://github.com/briar-systems/zunk) to the [mide](https://github.com/briar-systems/mide) you have the project open in. The model knows what you are looking at, and you see what it does.

## Installation

```sh
zunk install https://github.com/briar-systems/zunk-ext-mide
```

Requires zunk 0.3.0 or later. It asks for permission to run `mide`. There is no need to configure a separate MCP server or choose a provider of `context`.

It needs mide on the path, with MCP on: run "MCP: Turn On or Off" from the palette, or set this in mide's `config.toml`.

```toml
[mcp]
enabled = true
```

## What it does

- When you write to the model, it is told the file, the cursor and the selection you have in mide, and which files are unsaved. "Fix this" works. It is told only when that changed since the last time, and only about files in the project.
- What zunk reads and changes moves the agent's cursor in mide. Click on "1 agent" in mide's status bar to follow it. Subagents have cursors of their own.
- zunk's own tools go on reading and changing the files, so approval, `/undo`, `/rewind` and `/changes` work as always. mide reads a changed file again, as one step that its own undo takes back too.
- A file with unsaved changes in mide is not changed by zunk's file tools, nor read from disk by the main agent. The model reads it from the editor, and asks you before it saves it. Only then can it change it, so `/undo` puts back what you had.
- If `/undo` or a race changes a file while it has unsaved text in mide, the text stays, and zunk tells you.

The editor is the one that has the project folder, or a folder above it, open. If there is none, it is the only one that has a folder inside the project open. It is looked for each time you write, so it can be closed and opened as you like. Without one, nothing is sent to the model.

## Tools

While the editor is there, `mide` offers these actions:

| `do` | What the model gets |
|---|---|
| `user` | Where you are and what you selected. With `wait`, your next move, for up to a minute |
| `problems` | What the language server and the last build found, for a file or the project |
| `read` | A file with unsaved changes, as the editor has it |
| `save` | Writes the unsaved changes of a file to disk. Asks for approval |
| `tools` | Names of the native tools, or the description and arguments of the one named by `tool` |

`mide_call` uses those tools on the same connection. For example, ask `mide` for `{"do":"tools","tool":"code"}`, then call `mide_call` with `{"tool":"code","arguments":{"what":"symbols","path":"src/main.mach"}}`. Only the schema you ask for is sent. Paths in these calls are as the editor names them, which can differ from the project. The extension picks the instance.

**Approving a native call lets the model work in the editor as you can.** That includes the other open folders, the keyboard and the shell. Check the arguments. The default policy asks even for native reads. For changes with zunk undo, keep using zunk's file tools. When pairing in a live buffer, read it first and pass its version with the change. Use mide's undo for those edits. Neither zunk undo nor mide undo takes back a shell command.

`/mide` looks again and shows the selected instance. Asking the `user` tool directly also gives the instance and keyboard focus, even when a canvas covers the only file.

If more than one editor has the project open, start zunk with `zunk -s mide.instance=1234` using the running editor's ID. This works for any root of a multi-folder project. A missing or unrelated instance leaves the integration off rather than choosing another editor. IDs change when mide restarts.

## Settings

| Setting | Default | |
|---|---|---|
| `mide.program` | `mide` | The program to run |
| `mide.instance` | `0` | Use only a matching instance with this ID, or `0` for automatic selection |
| `mide.tell_place` | `true` | Tell the model where you are when you write to it |

## Limits

- Linux and macOS only. On Windows it stays off.
- Shell commands can change files with unsaved text. mide keeps the text and asks before it saves over the change.
- A selection of more than 60 lines is told by its place only, and its text is cut at 4000 bytes.
- mide shows the agent in a file that is not open only while you follow it.
- `wait` is passed over while subagents work, as they would have to wait too.
- An editor that takes longer than a second to answer is left alone for 30 seconds, and its unsaved text is not looked at in that time. mide still keeps it.
- mide cannot tell zunk that its MCP is off, so that looks the same as no mide.
- Native waits are in milliseconds. They are refused while agents are at work. For `shell`, use `wait` rather than `until_exit` and pass `run` to wait again.

## Test

```sh
test/verify.sh
```

Runs zunk and mide in a folder of their own with a scripted model, in about ten seconds. It needs python3.

## License

MIT

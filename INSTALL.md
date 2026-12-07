# Installing tidy-moves (for Claude)

Someone asked you to install this plugin.

## 1. Install the plugin

`/plugin` may not run in the desktop app's Code tab or the VS Code panel, so install from the shell with the Claude Code CLI. The desktop app ships its own `claude` executable, which may not be on PATH (`CLAUDE_CODE_EXECPATH` points to it).

```bash
"${CLAUDE_CODE_EXECPATH:-claude}" plugin marketplace add octooking-byte/tidy-moves
"${CLAUDE_CODE_EXECPATH:-claude}" plugin install tidy-moves@tidy-moves-market
```

In PowerShell the `${...:-claude}` form does not work. Use `claude plugin ...`, or `& $env:CLAUDE_CODE_EXECPATH plugin ...` when `claude` is not on PATH.

## 2. Check Python

The scripts need Python 3.8 or later and nothing else. Run `python3 --version` (on Windows `py -3 --version`; a bare `python` there may be a Store stub that prints nothing). If neither works, tell the person to install Python from https://www.python.org/downloads/ and stop.

## 3. Tell the person

- Start a new session. The plugin loads there.
- Then say "tidy the folders of this project".

Do nothing else: no other downloads, no settings changes.

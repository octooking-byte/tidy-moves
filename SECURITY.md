# Security policy

## Supported versions

Only the latest release gets fixes. Update with `claude plugin update tidy-moves@tidy-moves-market`.

## Reporting a vulnerability

Please do not open a public issue. Use the private report form instead:
https://github.com/octooking-byte/tidy-moves/security/advisories/new

Include what you ran, what happened, and your version. Expect a first reply within 7 days.

## What the project runs

Python scripts from the standard library only. They read and write files inside the project folder you point them at.
`find_traces.py` reads (never writes) Claude's own setup under `~/.claude` to report stale paths.
`move_paths.py` writes outside the project only to files you list under the plan key `outside` (for example your own hooks), and there only paths that name this project (`$CLAUDE_PROJECT_DIR/`, `~/`, the full project path, `./` and `../` links). `rename_bare_names.py` never writes outside the project and keeps an undo file with the changed spots only (no file text). Its `--undo` is a dry run until you add `--apply`, and it takes the root from the same plan (never your home folder or a drive top), runs only on an undo file in that plan's `log_dir`, and stops on paths that leave the project or go through a link. They do not use the network and
they never delete files: `move_paths.py` moves them and writes an undo plan. A plan whose old or new path leaves the project (`../`, an absolute path, `~/`, or a folder link that points outside) stops before anything moves.
Inside the project, a file or folder link is moved but never followed: nothing it points at is read for rewriting or written.
Logs write paths outside the project from `~`, never with your home folder's name. `PROJECT_MAP.md` gives no note for links,
secret-named files (`.env`, `*.pem`, ...) or a first line shaped like a key or token. Output files you name on the command line (`--candidates`, `--out`) go where you point them.

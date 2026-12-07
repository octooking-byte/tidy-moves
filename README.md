# tidy-moves

**A skill for asking Claude Code to tidy a project's folders, so that the project still runs after the move.**

- It moves files and rewrites the code, docs and configs that name their paths.
- It suggests where each misplaced file belongs, with a reason, and moves only what you accept.
- It checks for broken paths after the move, and every run writes an undo plan.
- Whether the names and the structure are good is decided by you, with a score.

[한국어](README.ko.md)

<img src="docs/demo_en.svg" width="820" alt="Seven screens from one run on market-web, a made-up web shop: the folder tree before, the table of misplaced files, the dry run, the apply, the lines that were rewritten, the check of Claude's own setup, and the folder tree after.">

The picture shows one real run on market-web, a made-up web shop of 118 files that [docs/make_example.py](docs/make_example.py) builds. Only the yellow captions and the one line in brackets are notes. The rest is tool output.

When a run ends, a result page (HTML) like the one below is written next to the log. The bands at the top show which folder each file moved from and to; the thicker the band, the more files. Under them are the files moved, the paths rewritten and the broken paths. The folders before and after start with only the changed files; turn off "Changed only" to see every folder. The picture comes from the same run as the one above. To see the page itself, download [the example page](docs/result_example_en.html) and open it in a browser.

<img src="docs/result_en.png" width="820" alt="The result page for market-web: bands from utils/, test_pages/, notes/, new folder/ and misc/ to eleven new folders; the numbers 46 files moved, 72 paths rewritten in 70 files and 0 broken paths; then the folders before and after showing only the changed files.">

```
claude plugin marketplace add octooking-byte/tidy-moves
claude plugin install tidy-moves@tidy-moves-market
```

Start a new session and say `tidy the folders of this project`.

## Why tidy-moves

Moving a file breaks the code and docs that name its path. Nothing fails at the move. It fails the next time that code runs. So folders like `misc` never get tidied. tidy-moves is good at six things.

- **It rewrites the paths as it moves.** Other folder-tidying skills either leave paths alone or fix only what Claude's search happens to find. tidy-moves uses scripts to find and rewrite 13 ways of writing a path in code, docs, configs, `.gitignore` and hooks.
- **It checks Claude's own setup.** After the move it finds paths from before the move left in Claude's memory, `CLAUDE.md`, skills and hooks. It also finds hooks that call a script that is gone. None of the 11 folder-tidying skills we read does this.
- **The same plan gives the same result.** If you just ask Claude, Claude has to remember what it moved and where the fixes are needed. In tidy-moves the finding, the rewriting and the checking are done by scripts.
- **It gives a reason for every move.** It scores where each file belongs from who names whom and from shared words, and shows a destination and a reason on every row. Only the rows you accept move.
- **You can always go back.** Every run writes a log of what moved and why, and an undo plan. Even without a git commit, the undo plan moves every file back and rewrites the paths again. If you also ran `rename_bare_names.py`, undo that first. A commit before you start is still the surest way back.
- **You decide on the names and the structure.** When the tidy is done you score the folder names, the file names and the structure, and anything under 8 is redone.

The comparison with other skills comes from reading the docs of 11 folder-tidying skills on GitHub on 28 November 2026.

## How to use it

What you do yourself is answer in the chat four times. Claude does the rest by running the scripts.

| When | What Claude shows | What you type (example) |
|---|---|---|
| To start | | `tidy the folders of this project` |
| When you get the suggestions | The table of misplaced files (destination, tier, reason) | `move all the strong rows and likely row 2` |
| When you get the plan | The folder tree before and after, and the list of files to archive | `go ahead` |
| When it is done | The result page (folders and file names before and after, where each moved file came from and why), and the names it changed | `folder names 8, file names 7, structure 9, went where I asked 9` |

To go back, ask Claude to undo it, or run `python move_paths.py <log>.undo.json --apply`. If you also ran `rename_bare_names.py`, first run `python rename_bare_names.py <plan>.json --undo <time>_bare-names.bare.json --apply` with the same plan.

## Do you need it?

| Your project | Use it? |
|---|---|
| Scripts, docs and configs that name each other's paths | Yes |
| You work in it with Claude Code (it has memory, hooks, skills, `CLAUDE.md`) | Yes |
| Folders called `misc`, `temp`, `new folder`, `final_final` | Yes |
| A folder of photos or downloads that nothing points at | No. Any file manager will do |
| No Python 3.8 or later | Not yet |

## Install

| Where you use Claude Code | How to install |
|---|---|
| Terminal | Run the two lines at the top, then start a new session |
| Desktop app (Code tab), VS Code extension | Send Claude `install https://github.com/octooking-byte/tidy-moves`, allow the commands it runs, then start a new session |

**Claude, installing this for someone?** Follow [INSTALL.md](INSTALL.md).

Check Python with `python3 --version` (on Windows `py -3 --version`). It uses only the Python standard library and makes no network calls.

## The 17 features

| # | Feature | What it does |
|---|---|---|
| 1 | Whole project on one page | Prints every folder with its file count. Flags folders with more than 40 files directly inside, and folders whose names do not tell you what is in them |
| 2 | Finding misplaced files | One row per file: destination, tier (strong, likely, unsure) and reason |
| 3 | Naming rule | Folder names are written in the user's language, one or two plain words. Names a tool or a web address needs stay as they are. The description goes into README tables and the project map |
| 4 | All-or-nothing move | If one move fails, the moves already done are moved back |
| 5 | Pile warning | Says so before the move if a folder would end up with more than 40 files directly inside |
| 6 | Rewriting paths | Finds and rewrites 13 ways of writing a path |
| 7 | Telling look-alikes apart | Similar folder names, dates and names used as plain words are counted and reported, not rewritten |
| 8 | Renaming folders | Fixes code that uses only the folder name |
| 9 | Check after the move | Python syntax, paths, glob patterns and Markdown links |
| 10 | Claude's own setup | Finds paths from before the move left in memory, `CLAUDE.md`, skills and settings, and hooks that call a missing script |
| 11 | Git check | Before the commit, looks for files that vanished and files whose only change is line endings |
| 12 | Log and undo | Every run writes what moved and why, and an undo plan |
| 13 | Who writes, who reads | Reads the code and writes into your README which tool folder writes or reads which data folder |
| 14 | Project map | Writes `PROJECT_MAP.md` with a one-line note for every folder and file |
| 15 | Scoring | You score the names and the structure. An agent that did not do the tidying checks seven things |
| 16 | Result page | Writes an HTML page next to the log: bands showing where the files went, the files moved, paths rewritten and broken paths, then before and after side by side starting with only the changed files. A plan not applied yet and the folder as it is now open the same way |
| 17 | Output language | Add `--lang ko` and the screen output, the move log and the result page come out in Korean. Paths and file names are never translated |

What each feature rewrites and what it leaves alone is in the [reference](docs/reference.md). So is how to use the scripts without Claude.

## Test results

| Test | Result |
|---|---|
| 140 regression tests | Run them yourself: `python -m unittest discover tests` |
| Path rewriting, on a generated project of 20,003 folders | 0 wrong in 4,656 cases |
| Finding misplaced files, on a generated project of 19,102 folders | 0 wrong in 5,229 strong and likely rows |
| One real project, already tidied by hand | 2 wrong in 4 strong and likely rows |

The generated projects have clean names and the tool does well on them. Real projects are messier. So read the reason on every row, then choose. The tool has not yet been run on large public repositories.

These numbers say only that paths still work and that files reach the right subject folder. Whether the names read well and whether the structure suits the project is scored by you on each project. The full tables are in the [reference](docs/reference.md#the-tests-in-full).

## What it cannot see

- Paths built at run time, passed in as arguments, or kept in a variable made in another file.
- Published pages, shortcuts (`.lnk`), sync apps, and paths from before the move in the chat you have open.
- Paths a tool reads from its own base folder, like MkDocs `nav` entries written from inside `docs/`.
- Whether a file is in the right folder. The table is a suggestion with a reason. You decide.

After a move, run one light tool and your build. The check covers paths it can read, not behaviour.

## Troubleshooting

| Problem | Fix |
|---|---|
| The skill does not show up | Start a new session. Check with `claude plugin list` |
| On Windows `python` is not found, prints nothing, or opens the Store | Use `py -3` |
| The plan check stops | It names the rows. Moves that build on each other go in separate runs |
| The dry run warns about piles | The plan sends many files into one flat folder. Give them real subfolders |
| A hook went quiet after a move | Run `find_traces.py`. Fix the rows under `broken hook` |
| You want to undo | `python move_paths.py <log folder>/<name>.undo.json --apply`. After `rename_bare_names.py`, undo that first: `python rename_bare_names.py <plan>.json --undo <log folder>/<time>_bare-names.bare.json --apply` |
| Paths longer than 260 characters fail on Windows | Turn on Windows long paths, or keep the project path short |
| Non-English text looks broken in a Windows console | `python -X utf8` |
| You want the newest version | `claude plugin update tidy-moves@tidy-moves-market` |
| You want it gone | `claude plugin uninstall tidy-moves@tidy-moves-market` |

Issues get a first reply within 7 days.

## How it works

- The scripts read and write files inside the project folder you point them at.
- One exception, and only if you ask for it: files matched by the plan key `outside` (for example your own hooks under `~/.claude/hooks`) are rewritten too. There only paths that name this project change (`$CLAUDE_PROJECT_DIR/...`, `~/...`, the full project path, `./` and `../` links). A bare `data/x.csv` may belong to another project, so it stays.
- `find_traces.py` also reads Claude's setup under `~/.claude`. It writes nothing there.
- They do not use the network.
- They do not delete files. `move_paths.py` moves them, stops before a move would land on an existing file, and writes an undo plan.
- The skill text in `skills/tidy-moves/SKILL.md` tells Claude the order, what to show you, and when to stop and ask.

## License

MIT. See [LICENSE](LICENSE).

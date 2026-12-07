# tidy-moves reference

[README](../README.md) · [한국어](reference.ko.md)

What each feature rewrites and what it leaves alone, how the tool was tested, and how to use the scripts without Claude.

## The order of one run

| Step | What Claude does by running the scripts | What you do in the chat |
|---|---|---|
| 1 Look | Shows the whole project on one page and flags the folders that need work | Nothing |
| 2 Suggest | Gives a destination and a reason for each misplaced file | Say which rows to move |
| 3 Move | Moves the files and rewrites the paths | Read the plan and say go |
| 4 Check | Finds broken paths and paths from before the move left in Claude's setup | Read what Claude reports |
| 5 Record | Writes a log, an undo plan and a project map | Give your scores for the names and the structure |

### Follow one file through

This is the refund webhook file of the example project, `misc/refund_webhook.py`, going through the five steps. The boxes hold lines the tools really printed on the example project. Only the temporary folder paths were shortened.

1. **Look.** The `misc` folder gets a flag: its name does not tell you what is in it.

   ```
   ├─ misc/                         3   !! name says nothing
   ```

2. **Suggest.** One row gives the destination and the reason. You accept the row.

   ```
   #3 misc/refund_webhook.py
       -> app/billing/refund_webhook.py   +0.52   2 of the 3 files it names belong in app/billing; its words match app/billing: invoice, refund, card
   ```

3. **Move.** The file moves, and the line that pointed at it is rewritten.

   ```diff
   - HOOK = ROOT / "misc" / "refund_webhook.py"
   + HOOK = ROOT / "app" / "billing" / "refund_webhook.py"
   ```

4. **Check.** 0 broken paths. It reports 1 old path left in Claude's memory.

   ```
   check: syntax errors 0 | missing paths 0
   [old path] still holds an old path from the plan: 1
      [memory] ~/.claude/projects/shop-api/memory/notes.md: misc/refund_webhook.py  ->  app/billing/refund_webhook.py
   ```

5. **Record.** What moved and why goes into a log file.

   ```
   log -> docs/moves/20261128_140844_shop-api.md
   ```

At the end the file is in `app/billing/`. The lines that pointed at it point at the new place. What moved and why is in `docs/moves`.

The 17 features below are grouped by these steps.

## The 17 features

### Step 1. Look

#### 1. Shows the whole project on one page

`tree_view.py` prints every folder down to a depth with its file count. It flags two things:

- a folder that holds more than 40 files directly inside;
- a folder whose name does not tell you what is in it (`misc`, `temp`, `new folder`, `final_final`, `backup_old`).

Archive folders are not flagged.

### Step 2. Suggest

#### 2. Finds the files that sit in the wrong place

`affinity.py` scores every file against every folder. Half of the score comes from who names whom: where the files it names live, and where the files that name it live. The other half comes from the words it shares with the folder.

A misplaced file becomes one row. Every row has a tier.

| Tier | Meaning | How you accept it |
|---|---|---|
| strong | the naming and the words point at the same folder | accept them as a batch |
| likely | one kind of evidence points there, the other does not disagree | accept all, some rows by number, or none |
| unsure | the evidence disagrees, or no subfolder clearly fits | not moved by default. You choose a folder or leave it |

Rules the tool keeps so that it makes fewer wrong suggestions:

- A folder whose name does not tell you what is in it is not suggested as a destination.
- A folder is sent only file types it already holds.
- When a neighbour is itself misplaced, the place it belongs counts as evidence, not the place it sits.
- Words every program has (`path`, `root`, `self`, `import`) are not evidence.
- A file that sits almost alone in its folder and names no other file stays at unsure.
- An index that names files all over the project is not used as evidence.
- With `--depth 2` or deeper, a move that would leave the file's top folder stays at unsure.
- Loose files at the top (`README`, `LICENSE`) and archive folders are left alone.

`affinity.py --to-plan` turns the rows you accepted into a plan file (`plan.json`). The plan skips `.claude/worktrees/`, where other branches keep their copies.

#### 3. Names folders for people, describes them for Claude

`references/naming.md` holds the rule.

- Folder names a person sees stay at one or two plain words.
- What the folder holds, who reads it and what breaks if it moves go into README tables and the project map.
- Unused things go to an archive folder named `what_reason_YYYYMMDD`. They are not deleted.

### Step 3. Move and rewrite

#### 4. Moves by the plan, all or nothing

`move_paths.py plan.json` is a dry run. It counts what would change, shows up to three changed lines in each file (so a name rewritten by mistake shows before `--apply`; a line is cut at 100 letters and a line that looks like a key is hidden), and touches nothing. `--apply` moves. If one move fails, the moves already done are moved back and no text is touched.

Commit or copy the project before `--apply`. The undo plan also moves files back, but git is the surer net.

The plan is checked before anything moves. It stops on any of these:

- a source that is missing;
- a destination that is taken;
- a path listed twice;
- two moves into the same destination;
- a move inside another moved folder;
- a move that lands in a moved place;
- a folder moved into itself;
- a path outside the root, or through a folder link that leads outside it;
- the log folder or the plan file inside a folder the plan moves.

#### 5. Warns before files pile up

If a plan would leave a folder with more than 40 files directly inside, and more than it holds now, the dry run says so and names the folders. The line starts like this:

```
[warning] after this plan 17 folders would hold more than 40 files directly inside, more than now: src/products/ 0->456, src/reports/ 0->447, ...
```

Fix the destinations, then apply.

#### 6. Rewrites the paths that pointed at the old place

It finds and rewrites 13 forms.

| Form | Example |
|---|---|
| Path from the top folder of the project, in code or prose | `"data/x.csv"`, `` `scripts/seed_db.py` `` |
| Absolute path that leads into the project | `C:/work/shop/data/x.csv` |
| After a variable that stands for the top folder | `$CLAUDE_PROJECT_DIR/scripts/x.py`, `${workspaceFolder}/…`, `~/…` |
| Backslashes, also escaped in JSON | `data\x.csv`, `"data\\x.csv"` |
| Links in Markdown, HTML, JS and CSS, read from the file's own folder | `[setup](../misc/setup.md#install)` |
| `./` and `../` paths in JSON, YAML, TOML, INI and Dockerfiles, read from the file's folder, or from the root when nothing by that name sits or will sit next to the file. `package.json`, `tsconfig.json`, `jsconfig.json`, compose files, `Cargo.toml`, `pyproject.toml` and `dvc.yaml` always use their own folder; below the root their paths without `./` are counted as alike, not rewritten | `"./scripts/build.js"` |
| `./` and `.\` paths in scripts and prose, read from the working folder (the root). A name that sits next to a file below the root is that file's own (a notebook's `./data`): it keeps pointing there, and follows that folder when it moves | `"./data/x.csv"`, `.\tools\build.py` |
| Pieces glued with `/` | `ROOT / "misc" / "refund_webhook.py"` |
| `os.path.join` | `os.path.join(BASE, "misc", "x.py")` |
| Code that climbs up from `__file__`, in a file that moved deeper or shallower (plan key `fix_file_roots`) | `Path(__file__).resolve().parent.parent` becomes `parents[2]` |
| `.gitignore` lines, including exceptions | `/data/raw/`, `!/data/raw/keep.csv` |
| Links inside a file that moved | read from its old folder, rewritten for the new one |
| Names saved in either Unicode form (NFC, NFD) | a folder named on a Mac, read on Windows |

Line endings stay as they were. A file that is not UTF-8 is not guessed at: it is listed, the log names it under "Could not be read", and the exit code is 1 (`rename_bare_names.py` skips it without listing it). Virtual environments (`venv`, `.venv`), `node_modules` and folders whose name starts with a dot are searched only when a `search` pattern starts with their name (`.claude/**/*.json`). Below such a folder they stay shut: `web/**` does not open `web/node_modules`. Folder links are never followed.

#### 7. Leaves look-alikes alone

These are counted and reported, not rewritten:

- another folder with a similar name: `rawdata/x.csv`, `other/data/x.csv`;
- another file: `x.csv.bak`;
- a longer name that starts with the old one, in any alphabet: `data_old/`, or `메뉴판.csv` when `메뉴/` moves. A Korean, Japanese or Chinese letter right after a Latin name (`data/raw에`) is read as a word ending and rewritten, unless a file or folder by the longer name (`bgm素材/`) sits beside it;
- a backslash and an escape letter, as in `"data\n"`, unless an entry of that name exists (`data\new.csv` when `data/new.csv` is there);
- a name right after `@`, `~`, `$` or `:`: `@types/node`, `~assets/x` and `host:data/x` are a package scope, an alias and another machine (the next entry of `PYTHONPATH=src:utils/x` stays too);
- a quoted word inside a notebook: `.ipynb` writes `df["data"]` as `df[\"data\"]`;
- a path joined to another by a colon or a scheme: the compose volume `./docs:/srv/docs`, Godot's `res://assets/x`;
- a path without `./` in a package's own config below the root (`"main": "lib/index.js"` in `packages/foo/package.json`); when the package moves its own folder, fix it by hand;
- a `./` path in a compose file below the root that is used with several `-f` files: compose reads it from the first file's folder, this tool from its own;
- a single name used as a word or a label: `"menu"`, `{"scripts": …}`;
- number names: `2024/11/27` is a date;
- `../x` in Python and shell, which depends on the working folder, not the file;
- the bare name of a file moved from the top of the project: `open("seed.json")` could mean any folder. The dry run lists the files that mention it, so you can fix them by hand.

#### 8. Fixes bare folder names after a rename

`rename_bare_names.py` handles code that uses only the folder name as a path piece.

- Renamed: `DATA / "shop_list_final"`, `"shop_list_final/x.csv"`
- Left alone: a name with a dot after it (`settings.json`), a name standing alone, a quoted name after a comma outside `join(...)`, `joinpath(...)`, `resolve(...)` or `Path(...)` (`get("x", "data")`, a JSON list), `ROOT / "name"` outside Python, number names, and any file outside the project

Use it for distinctive names renamed one way. A name renamed two ways in one plan (`web/assets` to `static`, `api/assets` to `files`) stops it: run each in a plan of its own.

The tool tells you how many uses it left alone, and shows up to three changed lines per file. With `log_dir` in the plan, `--apply` first writes `<time>_bare-names.bare.json`. It keeps only the changed spots (place, new piece, old piece), never a file's text, so no secret is copied. `python rename_bare_names.py <plan>.json --undo <that file>` shows the folder, the files and the lines it would write; add `--apply` to put them back. The undo takes the root and the names from the same plan, not from the undo file: it runs only on an undo file in that plan's `log_dir`, and puts back only names the plan renamed, only where the new name still sits. A file that changed since is left as it is and listed.

### Step 4. Check

#### 9. Checks that nothing broke

It runs at the end of `--apply`. You can also run it on its own with `--check`.

- Python files still parse;
- path strings under the prefixes you chose exist (plan key `check_prefixes`);
- glued paths exist;
- globs match at least one file;
- Markdown links resolve;
- links in HTML, JS and CSS files (`href`, `src`, `url()`, and `import` or `require` of `./` and `../`) resolve.

#### 10. Checks Claude's own setup

`find_traces.py` reads this project's Claude files and your personal ones under `~/.claude`. It reads only. It writes nothing there.

| Report | Meaning |
|---|---|
| broken hook | a hook command or MCP server points at a script that is not there. It fails without a word, so fix it first |
| old path | memory, a skill, `CLAUDE.md` or settings still holds a path from the plan |
| missing path | a path in this project that does not exist now |

It reads only this project's memory folder, not another project's.

#### 11. Checks git before the commit

Before the commit the skill checks two things:

- no tracked file was deleted without showing up at a new place;
- files whose only change is line endings are put back.

### Step 5. Record

#### 12. Writes a log you can undo from

Each `--apply` writes four files into the log folder you chose:

- `YYYYMMDD_HHMMSS_title.md`: what moved, why, which texts were rewritten, the check result, and the folder tree before and after;
- the plan as `.json`;
- the reversed plan as `.undo.json`. `python move_paths.py <name>.undo.json --apply` moves everything back;
- the result page as `.html`: the folders before and after, side by side.

The plan and the undo plan are written before anything moves. If they cannot be written, nothing moves. If you ran `rename_bare_names.py` after this plan, undo that first (`<plan>.json --undo <time>_bare-names.bare.json --apply`), then this plan. The other order leaves renamed pieces such as `DATA / "new"` pointing at a folder that moved back.

Logs do not overwrite each other. A second run in the same second gets its own name, and an undo run writes a log of its own.

If a text cannot be read or written (locked or read-only), the run goes on. The unwritten file is listed and the exit code is 1.

#### 13. Writes "who writes, who reads" from the code

`relation_table.py` reads the tool code and writes a table into your README between two marker lines. The table says which tool folder writes or reads which data folder. `--check` exits 1 when the table no longer matches the code. Put it in a build step and a stale table gets caught.

#### 14. Writes a project map

`project_map.py` writes `PROJECT_MAP.md` and `.json`.

- Every folder and file gets a one-line note.
- A table shows where moved things are now. It follows a file through several moves.
- Notes come only from README tables and the first line of each file. Nothing is made up. A blank note means the file has none, or its line looks like a key, a token or personal numbers, or a CSV first row is data.
- `--find WORD` searches the map.

#### 15. Scores the result on two axes

`references/review.md` fixes what each score from 1 to 10 means.

- Human axis: **you** score folder names, file names, the structure, and whether things went where you asked. Claude shows the evidence and does not fill in a score. The evidence is the folder trees before and after, the names it changed, and a five-question guess test from names alone.
- AI axis: a read-only agent that did not do the tidying scores seven things it can check, from "does the code still run" to "would an engineer who knows this kind of project expect this layout". On names and structure it gives notes, not scores.

Only the failed items are redone.

### Step 5, continued

#### 16. Writes a result page

`--apply` writes an `.html` page with the same name next to the log.

- At the top, a flow chart: each band goes from a folder before to a folder after, and its width is the number of files moved.
- Under it, three numbers: files moved, paths rewritten (and in how many files), and broken paths left after the check.
- At the bottom, before on the left and after on the right. "Changed only" is on when the page opens, so only moved and rewritten files show. Turn it off to see every folder.
- A moved file is marked in both columns. On the right it says which folder it came from; hover to see the reason.
- Files whose paths were rewritten, this run's log files, piles and folders whose names say nothing get a label.
- With "Changed only" off, a folder with more than 12 files shows the first 12; the rest open under "N more".
- `python result_page.py <project> plan.json --out ../plan.html` shows a plan before it is applied, and `python result_page.py <project> --out ../now.html` shows the folder as it is now, the same way. Keep the pages outside the project: inside it, `--apply` rewrites the paths in them too.
- The page is one file made with the standard library and opens without a network. [An example](result_example_en.html) from a made-up web shop, market-web (118 files), built by `make_example.py`.

#### 17. Chooses the output language

Add `--lang ko` to any script and the screen output, the move log and the result page come out in Korean. The `TIDY_MOVES_LANG=ko` environment variable works too. Paths, file names and the tier names (strong, likely, unsure) are never translated.

## The tests in full

### Path rewriting

The project was built in memory with the right answer known in advance: 20,003 folders and 60,047 files. Then 1,003 folders and files were moved.

| Planted | Cases | Wrong |
|---|---|---|
| Paths to rewrite (plain, absolute, backslash, JSON-escaped, links, glued pieces, `os.path.join`, single names) | 3,012 | 0 |
| Code that climbs up from `__file__` | 588 | 0 |
| Links inside moved files | 357 | 0 |
| `.gitignore` exceptions and hooks | 70 | 0 |
| Look-alikes that must not change | 396 | 0 |
| Line endings kept, non-UTF-8 files reported | 178 | 0 |
| Old paths in Claude's memory and broken hooks found | 55 | 0 |

### Finding misplaced files

A generated shop project: 19,102 folders and 31,313 files. 5,422 files were put on purpose in the wrong subject area, or in folders whose names do not tell you what is in them.

| Tier | Rows | Right | Wrong |
|---|---|---|---|
| strong | 3,757 | 3,757 | 0 |
| likely | 1,472 | 1,472 | 0 |
| unsure | 133 | 70 | 63 |

- Accepting strong and likely moved 5,229 files. 0 went to a wrong area and 0 were moved that should have stayed.
- 193 misplaced files stayed where they were.
- The 63 unsure rows that were not right: 48 files that were already in the right place, 12 pointed at a wrong area, 3 with no folder chosen. An unsure row does not move unless you pick it.

### One real project

A project already tidied by hand: 376 hand-made files in 28 folders.

- The tool flagged 60 files: strong 1, likely 3, unsure 56.
- Of the 4 strong and likely rows, 2 were arguable and 2 were wrong.
- One wrong row was a data file built from a raw file. Its words resemble the raw file's.
- The other was a web function. It shares words like `meta` with the pages.

### What these numbers do not say

The numbers cover two things only: paths that still work, and files that reach the right area.

Three things are not in them. On each project they are scored by you and by an independent agent (feature 15).

- whether the names read well;
- whether the layout is clean and suits the project;
- whether a senior engineer would accept it.

Pass `--exclude` for build output and asset folders such as photos. The tool has not yet been run on large public repositories.

## Use the scripts without Claude

Clone the repository and run them with Python. On Windows write `py -3` where these lines say `python`.

```
git clone https://github.com/octooking-byte/tidy-moves
cd tidy-moves
python skills/tidy-moves/scripts/tree_view.py <project> --depth 2
python skills/tidy-moves/scripts/affinity.py <project> --depth 2 --exclude dist build photos --candidates candidates.json
python skills/tidy-moves/scripts/affinity.py --to-plan candidates.json --tiers strong --out plan.json
python skills/tidy-moves/scripts/move_paths.py plan.json
python skills/tidy-moves/scripts/move_paths.py plan.json --apply
python skills/tidy-moves/scripts/find_traces.py <project> plan.json
```

A plan is a small JSON file. Each move is `[old, new, reason]`.

```json
{
  "root": ".",
  "moves": [["misc/refund_webhook.py", "app/billing/refund_webhook.py", "names two billing files"]],
  "search": ["**/*.py", "**/*.md", ".claude/**/*.json", ".gitignore"],
  "check_prefixes": ["app/", "misc/"],
  "fix_file_roots": true,
  "log_dir": "docs/moves",
  "title": "tidy-misc"
}
```

The log and the undo plan are written only when `log_dir` is set. In this example they go into `docs/moves` inside the project. Every key is described at the top of `move_paths.py`.


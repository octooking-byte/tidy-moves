---
name: tidy-moves
description: Reorganize the folders and files of a project Claude works in, so a newcomer can find things, nothing breaks after the move, and Claude does not lose its way. Plans moves by an affinity score, moves unused things to an archive, rewrites the paths that pointed at the old places in code, docs, configs and .gitignore and in Claude's hooks, skills and memory (there only paths that name this project), finds any old path left in Claude's setup, checks for broken paths, writes a "who writes, who reads" table from the code and a project map, and scores the result on a human axis and an AI axis. Use when the user says "tidy this folder", "reorganize the project", "I can't tell what these files are", "move this to archive", "rename these folders", "make a README for each folder", "project map", or 「폴더 정리」 「세부 폴더 정리」 「보관으로 옮겨」 「이름이 뭔지 모르겠다」.
---

# tidy-moves: names a person can read, moves that do not break, a Claude that still finds its way

Moving a file is easy. What breaks is everything that pointed at it: a path string in a script,
`ROOT / "data" / "x.csv"` glued from pieces, a `Path(__file__)` that climbs to the project root,
a `.gitignore` exception, a hook in `settings.json`, a line in Claude's memory.
This skill moves things and fixes all of those in the same run, then proves nothing broke.

## Order at a glance

Run every script with `--lang` set to the language the user speaks with you (`--lang ko` for Korean). Paths and file names are never translated.

```
0 what kind of folder -> 1 inventory (who makes it, who reads it) -> 2 count the couplings
  -> 3 place each file (affinity score) -> 4 name (two layers)
  -> 5 plan, move_paths (dry run, apply), rename_bare_names, check
  -> 6 diagnose Claude's setup (find_traces) and git safety
  -> 7 README, relation table, project map
  -> 8 review on two axes, redo only what failed -> 9 move log and finish
```

| tool (scripts/) | what it does | step |
|---|---|---|
| `affinity.py` | scores where each file belongs and lists the misplaced ones as candidate rows (destination, tier strong / likely / unsure, one-line reason) for a person to pick from. `--to-plan` turns the accepted rows into a plan | 3 |
| `move_paths.py` | moves by a plan (all or nothing), rewrites paths (plain, absolute, file-relative links, config `./` paths, glued pieces, `os.path.join`), fixes `__file__` climbs, checks syntax, missing paths, glued paths, globs and markdown links, writes a move log and an undo plan. `--check` runs the checks alone | 5 |
| `tree_view.py` | one-page folder tree with file counts; flags folders that hold too many files directly inside and folders whose name says nothing. `move_paths.py` runs it before and after every apply and writes both trees into the move log | 1, 5, 9 |
| `rename_bare_names.py` | after a folder rename, fixes places that use only the folder name as a path piece (`DATA / "shop_list_final"`, `"shop_list_final/x.csv"`) | 5 |
| `find_traces.py` | finds old or missing paths in Claude's setup: memory, CLAUDE.md, skills, agents, commands, hooks, settings, `.mcp.json`, scheduled tasks | 6 |
| `relation_table.py` | reads tool code and writes "which tool folder writes or reads which data folder" into README markers. `--check` exits 1 when stale | 7, 9 |
| `project_map.py` | writes `PROJECT_MAP.md` and `.json`: every folder and file with a one-line note, plus where moved things went. `--find WORD` searches it | 7, 9 |
| `result_page.py` | an HTML page of the run: bands showing where the files went, the files moved, paths rewritten and broken paths, then before and after side by side (starts with only the changed files), each moved file marked with where it went and why. `--apply` writes it next to the log; run it alone for the folder as it is now or for a plan not applied yet | 5, 9 |
| `lang.py` | `--lang ko` or `--lang en` on any script: screen output, the move log and the result page come out in that language | all |
| `references/naming.md` | the two-layer naming rule and words to avoid | 4 |
| `references/review.md` | what each score from 1 to 10 means, the human test, the AI reviewer prompt, pass marks | 8 |

Run the scripts with `python` (3.8 or later, standard library only). On Windows use `py -3`.

**Keep a move log every time.** `move_paths.py --apply` writes one into `log_dir` (what, why, from where to where,
which texts were rewritten, the check result, how to undo). When paths break later, or Claude remembers an old place,
this log is how a person or Claude finds the way back. Never edit or delete old logs; correct them in the next one.

## 0. What kind of folder

| kind | how to tell | turn on or off |
|---|---|---|
| tidy code project | big folders exist, the insides are mixed | steps 1 to 9 as written |
| messy folder | no naming rule, many copies, deeper than three levels | add duplicate finding by file hash in step 1. Archive in one round, rename in another |
| Node or web project, monorepo | package.json, tsconfig, a bundler config | check with the build and the tests. Do not move across package boundaries |
| personal photos and documents | almost no code | turn off the code items in step 2. Check shortcuts, sync apps and photo libraries that hold paths |
| shared repository | open branches and pull requests | put moves alone in their own commit and tell people first. Do not edit content while moving |
| big folder (tens of thousands of files) | one chat would run out of room and forget why things moved | split the reading, not the moving: see step 10 |

- **A good tidy is judged on five things**: folder and file names, whether things went where the user wanted, how clean the structure is, whether it suits this project, and whether a senior engineer would accept it. Broken paths 0 is only the floor.
- **Places a tool or framework finds by a fixed path do not move**: `.github/workflows`, a framework's routes or functions folder (`pages/`, `app/`, `functions/`), `migrations/`, `public/`, a tests folder named in a config. List them before planning and put them in the README's "what must not move". `affinity.py` cannot know these.

## 1. Inventory: what is there, who makes it, who reads it

1. Count every item: name, size, count, modified date, first line.
2. For each item find who makes it and who reads it (hand this to read-only subagents when there are many).
3. Call something unused only after all of these come back empty. One caller is enough to keep it.
   - file-read strings and imports. A helper module that other tools import is in use.
   - glob patterns (`shop_*`) and names built in f-strings (`f"{name}_list.json"`).
   - when a word matches by chance, open the line and look.
4. In a messy folder, find duplicates by hash. Archive duplicates, do not delete them.
5. When a search finds "0", write down what that search cannot see.

## 2. Count the couplings: what breaks if this moves

| count | how to find | how it breaks |
|---|---|---|
| full path strings | `"folder/file"` | the file is not found. `move_paths.py` fixes these |
| glued pieces | `ROOT / "data" / "x.csv"`, `os.path.join(ROOT, "data")` | a plain text search misses them. `move_paths.py` fixes chains that start at the root and checks the rest |
| a folder variable plus a bare name | `DATA / "shop_list_final"` | full-path rewriting misses it: `rename_bare_names.py` |
| root math from the file's own place | `Path(__file__).resolve().parent.parent`, `parents[k]`, nested `os.path.dirname` | one level deeper and the root is wrong. `move_paths.py` fixes climbs that leave the moved item (`fix_file_roots`); climbs that stay inside a moved package move with it and stay |
| tools importing tools, reading a template next to them | `import other_tool`, `importlib`, `Path(__file__).parent / "template.html"` | they are not found from the new folder |
| dynamic paths | f-strings, `join(`, `glob(`, names with a date | both rewriting and the existence check can miss them. The check reports globs that match 0 files |
| name clashes | the same name already at the target, the same file name elsewhere | overwriting, rewriting the wrong file |
| Claude's setup | memory, CLAUDE.md, skills, hooks, settings, scheduled tasks, published pages | Claude remembers the old place and cannot read it, a hook stops without a word, a skill is ignored |
| .gitignore exceptions | `!folder/file` lines | if the exception keeps the old name, a tracked file silently leaves the repository |
| notes and address files | `.txt` | they keep the old name unless they are in `search` |
| guards | hooks that protect a template, patterns a hook watches (`folder/*template*.html`) | you must edit by hand, or the guard turns off without a word |

## 3. Place each file: the affinity score

`python scripts/affinity.py <root> --depth 2 --candidates candidates.json`

A "place" is a folder `--depth` levels under the root (`src/orders`, `data/orders`), or a shallower folder that holds files directly (`misc/`).

- **affinity = 0.5 x links + 0.5 x text similarity.**
  - links: of the files it names (or that name it), the share that **belong** in the place. A neighbour that itself sits in the wrong folder votes for where its own words say it belongs, so one misplaced file cannot drag its neighbours along. A neighbour of another kind (a doc that mentions a script) has no vote on where the script lives.
  - text similarity: TF-IDF cosine. Words split on snake_case and camelCase; Korean, Chinese and Japanese are cut into two-letter pieces. The file itself is left out of its own place.
- Each place gets a **cohesion** (its files' average score). A place far below the others probably mixes jobs: split or merge it.
- Every misplaced file becomes a **candidate row**: where it is, the real subfolder it should go to (next to the files it names, else the subfolder whose name matches its words), a tier and a one-line reason.

  | tier | meaning | what to do |
  |---|---|---|
  | strong | the files it names and its own words point at the same place | show the count and a few samples, move as a batch if the user agrees |
  | likely | one kind of evidence points there, the other does not disagree | show the table, let the user accept all, some rows by number, or none |
  | unsure | the evidence disagrees, or no subfolder there clearly fits | never moved by default. Show the list: the user chooses a folder or leaves it |

- **A person decides.** Show the candidate table to the user before anything moves. Then turn the accepted rows into a plan:
  `python scripts/affinity.py --to-plan candidates.json --tiers strong --ids 12,15,40 --out plan.json`
- Rules the tool already keeps: a folder whose name says nothing (`misc`, `temp`, `new folder`) is never a destination and its files are always candidates; a place never receives a file type it does not hold (no `.csv` into a folder of code); loose files at the top (README, LICENSE) are left alone unless `--loose`; archive folders are skipped. Words every program has (`path`, `root`, `self`, `import`, `const`) are not counted as evidence. A file that sits almost alone in its folder (two files or fewer) and names no other file is never rated above unsure: there is nothing to compare it with. A file that names eight or more files spread over four or more places (an index, a lock file, a move log) has no vote and is not a candidate. With `--depth 2` or deeper, a move that would leave the file's top folder is never rated above unsure: top folders usually separate kinds of things (code, tests, data, docs), and words and links cannot judge kind.
- **Leave out what a tool makes.** Pass `--exclude` for build output, published copies and asset folders (photos, map tiles) before you read the table: `--exclude dist build photos`. A copy always looks like it belongs with its original, and one such folder can add a thousand rows.
- The tiers are a guide, not a proof. In a generated test project every wrong suggestion landed in "unsure". On a real project that was already tidy (376 hand-made files) the tool still made 4 confident suggestions, and a person reading the reasons would turn down at least 2: derived data resembles its source, and web files share words like `meta` and `sans`. Read the reason on every row. A tool that only mentions another folder's subject stays where its job is; write that in the log.
- Use it for a new layout too: write candidate folder names and pick the layout where files split evenly with high scores.

## 4. Name: the surface for people, the depth for Claude

Follow `references/naming.md`. Claude does the work; people do the finding. So the surface (folder names a person sees in a file browser) is short and plain, and the depth (what it holds, who reads it, what breaks) goes into README tables and the project map.

| layer | read by | form | example |
|---|---|---|---|
| folders under a top folder (surface) | people | one or two words. A number in front only when order means something | `2_orders`, `checklists`, `sources` |
| two paired top folders | people and Claude | the same job gets the same number (data from tool 3 lives in data 3) | `scripts/3_ranking` and `data/processed/3_ranking` |
| README tables and the project map (depth) | Claude | long: what it holds, who writes and reads it, what breaks if it moves | "order exports, price checks, address fixes..." |
| files | Claude and tools | `job_target`, long is fine (32 to 50 characters) | `orders_build_monthly_report.py` |
| raw downloads | Claude | `source-what_YYYYMMDD` | `bank-payout-export_20261101` |
| archive folders | Claude | `what_reason_YYYYMMDD` (reason: old, rejected, adopted, unused, duplicate, wrong, bad-download, stopped, reference). Unknown date: the folder's last change | `site-v4-drawers_old_20261101` |

- Name folders in the user's language (a Korean user gets Korean names). Names a tool, host or web address looks for (`.claude`, `functions`, `public`, folders in a URL) stay as they are. See `references/naming.md` 0.5.
- No words that fit anything: manage, system, core, common, misc, util.
- One rule per level: no overlaps, no gaps, at most two levels deep, about ten items per level.
- Do not glue verbs or content lists onto surface names. Put them in the README table.
- After naming, compare the first few letters with the names on other levels. If two start the same, change the main word.
- Write what a number means as a pair. If you say "work order", read the direction from the code and list exceptions.
- Pick surface names with the human test (step 8). Name for people from the start.

## 5. Plan, move, check

1. **Plan**: show the before and after trees and the archive list to the user first.
2. **plan.json**: one row is `[old, new, reason]`. **Never leave the reason empty**: affinity score, the job it does, or the user's word. Set `log_dir` and `title`. Count that the plan covers every inventory item.
   - `search`: code, docs, configs, plus dot folders on their own (`.claude/**`, because `**` skips dot folders), `**/*.txt` (notes), and `.gitignore`.
   - `outside`: texts outside the root that call these paths, like `~/.claude/hooks/*.py`, skills, memory. There only paths that name this project change (`$CLAUDE_PROJECT_DIR/`, `~/`, the full project path, `./` and `../` links). A bare `data/x.csv` may be another project's, so it stays: `find_traces.py` (step 6) lists those for you to fix by hand.
   - `exclude`: `.git`, the archive, generated files (the project map), this skill's folder. A word without `/` (`"archive"`) means a folder or file with exactly that name; a string with `/` (`"/docs/old/"`) is matched against the path from the root. The plan file and `log_dir` are always skipped. Look at excluded texts (archive READMEs) by hand.
   - Moves that build on each other go in separate runs: a folder and something inside it, a move that lands inside another moved place (`x -> y/x` with `y -> z`), a folder into itself. The plan check stops on all of them. It also stops when two moves share one destination: on macOS and Linux the second would overwrite the first.
3. **Dry run, then apply**: `python scripts/move_paths.py plan.json`, then `--apply`. Commit (or copy the folder) before `--apply`. If you renamed folders, then `python scripts/rename_bare_names.py plan.json` and `--apply`.
   - **Wait for the user's yes before every `--apply`.** Show the dry run first, with each file outside the root it will rewrite (the dry run prints the `outside` patterns). The same goes for `rename_bare_names.py --apply`.
   - Destinations are real folders, not piles. Send a file next to the files it calls, or to the subfolder whose name matches it. If the dry run says `after this plan N folders would hold more than 40 files directly inside`, the plan is dropping files into one flat folder: fix the destinations before `--apply`. Files with no clear home stay where they are and go on a "you choose" list for the user.
   - Order inside apply: move everything, then fix `__file__` climbs, then rewrite texts. If one move fails, the moves already done are moved back and no text is touched.
   - What counts as a match:
     - a root-relative path in code and prose (`"data/x.csv"`, `` `data/x.csv` ``);
     - the tail of an absolute path under this root, or after `$CLAUDE_PROJECT_DIR/` (quoted or not), `${workspaceFolder}/` or `~/...`;
     - after a leading `/` or `!/` in `.gitignore`;
     - in Markdown, HTML, JS and CSS, link targets and `./` `../` paths are resolved from the file's own folder (from its old folder if the file moved), with `#anchors`, `?queries`, `%20` and extensionless imports kept;
     - in JSON, YAML, TOML, INI and Dockerfiles, `./` `../` paths are resolved from the file's folder, then from the root (CI files and many Dockerfiles use the root).
   - Not a match, left alone and counted as look-alikes: `rawdata/x.csv`, `other/data/x.csv`, `x.csv.bak`, a one-part name standing alone (`"menu"` as a label or a word, `{"scripts": ...}` as a key), and number names (`2024/11/27` is a date). A one-part name is rewritten only when a separator follows it or the root comes before it. So a file moved from the top of the root keeps its bare uses (`open("seed.json")`): the dry run prints `bare names left alone` with the files that hold them. Fix those by hand.
   - Python and shell paths are relative to the working folder, not the file, so `../x` in a `.py` is never resolved. Glued pieces are rebuilt only when they start at a root-like name (`ROOT`, `BASE_DIR`, `PROJECT_PATH`, or a name built from `__file__` in the same file).
   - Old paths are matched in both Unicode forms (NFC and NFD), so names saved on a Mac are found too.
   - Texts that are not UTF-8 are not rewritten: `--apply` lists them, the log names them under "Could not be read", and the exit code is 1. Fix those by hand.
   - Virtual environments (`venv`, `.venv`), `node_modules` and dot folders are searched only when a `search` pattern starts with their name, and below such a folder they stay shut (`web/**` does not open `web/node_modules`). Folder links are never followed.
   - `rename_bare_names.py` renames a bare name only where it is shaped like a path piece: followed by `/` (`"name/x.csv"`), quoted after `/` in Python (`DATA / "name"`), or quoted as a later argument of `join(...)`, `joinpath(...)`, `resolve(...)` or `Path(...)` on the same line. A name with a folder before it, a dot after it (`settings.json`), a number name, a key or an argument (`get("x", "name")`), a backslash escape (`"name\n"` when no such entry exists) or a word stays, and the tool tells you how many such uses are left for you to look at. Use it only for distinctive names renamed one way: a name renamed two ways stops, so put those moves in separate plans. It never touches files outside the root. With `log_dir` it writes an undo file first, with the changed spots only (never a file's text). `rename_bare_names.py <plan>.json --undo <log_dir>/<time>_bare-names.bare.json`, with the same plan, is a dry run that shows the folder, the files and the lines it would write; add `--apply` after the user's yes.
4. **By hand**:
   - put a search path line before imports that call a tool in another folder.
   - edit guarded templates with your editor tool, and list guarded files up front.
   - fix `.gitignore` exception lines and confirm with `git check-ignore`.
   - make patterns that guards watch use `**`.
   - never hand-edit generated tables (relation table, project map). If a regex edit of a README overwrote the markers, run `relation_table.py --write` again.
5. **Check**: do all three.
   - `move_paths.py plan.json --check` (or the check at the end of `--apply`): syntax errors 0, path strings with `check_prefixes` exist, glued paths exist, globs match at least one file, markdown links resolve, web links (`href`, `src`, `url()`, `./` `../` imports) resolve. Give every missing path a reason: not built yet, a date placeholder, a path into another project, or really broken.
   - **Run the core tools from their new places**: one light tool and the build or deploy step that makes the result. Exit code 0, and the result is the same as before (only path comments or cache hashes changed). Build the deploy, do not publish it. In a repository the user did not write, do not run its code: show the commands and let the user run them.
   - `relation_table.py --check`: the "who writes, who reads" tables still match the code.
   - Search separately for imports by name: `importlib`, `spec_from_file_location`, `import_module`, `__file__).parent /`.

## 6. Diagnose: Claude's setup, errors, false alarms, things gone missing

`python scripts/find_traces.py <root> plan.json [more plans]`

| section | meaning | do |
|---|---|---|
| broken hook | a hook command or MCP server points at a script that is not there. It stops without a word | fix first |
| old path | memory, skills, CLAUDE.md or settings still hold an old place | show the user each line and its new path, then rewrite after their yes. For memory, edit the memory file the same way |
| missing path | a path in this project that does not exist now | give a reason: old note, result not built yet, placeholder, another project, really gone |

- It sees full paths only. After a rename-only round, search Claude's setup once more for the old bare name.
- False alarms it already drops: a new path that holds the old one (`scripts` -> `tools/scripts`), and short bare words. Its `--exclude` words are matched from the root (or from `~`), not from the whole disk path. People check the rest. Settings are read as JSON.
- It cannot see: published pages, shortcuts (.lnk), sync apps, old paths in the current chat (a new session forgets them). Tell the user this list.
- **Things gone missing**: count files per top folder before and after. If a count dropped, look in the archive and the plan.
- **git safety**: `git diff --cached -M30 --name-status <commit before> | grep ^D` must be empty: no tracked file deleted without showing up at a new place. Small files moved into an ignored folder show up here too. If not empty, add exception lines and check that the number of lines put back equals the number lost.

## 7. README, relation table, project map

- **README** in every folder, five parts:
  1. one line on top: what it holds
  2. a flow picture (main lines only, by hand)
  3. a table: subfolder, what is inside, who uses it, the source-of-truth file
  4. what must not move and why (helper modules, tools that call other folders, template places)
  5. how to add something new (surface name one or two words, details in the table)
- **Relation table**: never write "who writes, who reads" by hand. Hand-written relation sentences go stale after the next change.
  - put marker lines in the README: `<!-- tidy-moves:tools start -->` and `<!-- tidy-moves:tools end -->` (and `tidy-moves:data` for the data side).
  - `python scripts/relation_table.py <root> --tools <tool folder> --data <data folder> --write <READMEs>`
  - add `--check` to the project's build or index step, so a stale table is reported after tools change. Test it once with a correct and a broken README.
  - for a data folder with many files, put a "file, tool that reads it" table from the code into its README.
  - cannot see: paths passed in as arguments, path variables made in another file, folder names glued from pieces.
- **Project map**: `python scripts/project_map.py <root> [--archive NAME] [--log-dir docs/moves]`
  - writes `PROJECT_MAP.md` and `.json` at the root (or `--out`): top folders, subfolders, files with a note and a state (in use, archive), and a "Moved" table.
  - "Moved" reads every plan in the log folder and every `moves.json` in archive folders, and follows things moved several times (merged, moved back, moved with a parent folder) to where they are now.
  - notes come only from a README table row whose first cell is exactly the name, the folder README's first sentence, or the file's first line (docstring first). Nothing is made up. Many blank notes means: add one line at the top of those files.
  - search: add `--find WORD`. It prints only matching rows.
  - it is generated. Do not edit it; rebuild it at the end of every round.

## 8. Review: the human axis and the AI axis

Follow `references/review.md`. Every score has a fixed meaning (1 = moving boxes dumped on the floor ... 5 = an ordinary house where the notes fool you three or four times ... 8 = you come back and never get lost ... 10 = a show home). Without fixed meanings the same flaw scores 5 one day and 6 the next.

| axis | who | how |
|---|---|---|
| human | the user | **the user scores** folder names, file names, structure and "did it go where I asked" from 1 to 10. Claude shows the evidence (before and after trees, renamed names, the moves made on the user's word, a five-question guess test from names alone) and never fills in or suggests a score |
| AI | a read-only subagent that did not do the tidying | seven items it can check: jobs, code, AI navigation, contradictions, couplings, following the README, conventions (what an engineer who knows this kind of project expects). On names and structure it gives notes, not scores |

- Pass: the user gives 8 or more on each of the four and gets four of five guesses right; AI every item 7 or more and an average of 8 or more.
- Fix only the failed AI items and review again (three rounds at most). Still failing: take it to the user. If the user asks for more rounds, do more.
- Before fixing what a reviewer claims, open the code and confirm it. Reviewers are wrong sometimes.
- On a re-review, give the last score table, the flaw list and what you fixed, and ask only about the fixes and new flaws. A full re-read costs far more.
- Write down how deep each review went (files sampled, paths computed). A stricter reviewer scores the same folder lower.

## 9. Finish and the move log

**The move log is not optional.**
- Place: a `log_dir` such as `docs/moves/`. If the project's rules require approval for a new top folder, put it under an existing one.
- Written for you: `move_paths.py --apply` writes `YYYYMMDD_HHMMSS_title.md`, the plan as `.json`, the reversed plan as `.undo.json` (`move_paths.py <name>.undo.json --apply` moves everything back) and the result page as `.html`. A second run in the same second gets `~2`, so no log is ever overwritten. The plan and the undo plan are written before anything moves; if they cannot be written, nothing moves. A log folder or plan file inside a folder the plan moves stops the plan. If `rename_bare_names.py --apply` ran after the plan, undo that first with the same plan (`rename_bare_names.py <plan>.json --undo <log_dir>/<time>_bare-names.bare.json --apply`), then the plan. A text that cannot be written (locked, read-only) is listed and the run exits with code 1.
- Add by hand:
  - moves that did not go through `move_paths.py` (a merge, a move by hand) also get a plan `.json` in the log folder, or the project map cannot follow them. An undo run goes through `move_paths.py` and writes its own log.
  - before running an undo plan, or any plan you did not write in this session (one that came with a repository), show the user its `root`, its moves and its `outside` list, and run it only after their yes. A plan file can be planted.
  - each round, append to a summary file: scope and folder kind, naming rule, which affinity candidates moved or stayed and why, accidents and fixes, the diagnosis, the review scores, what the tools could not see, what was left and why.

**Finish**
0. Show the user the "Before and after" trees from the move log (written by `tree_view.py`, not drawn by hand), with the piled-up and vaguely named folders it flagged. Open the result page `<log>.html` next to the log for them: it shows the file names inside each folder and where every moved file came from. Before `--apply`, `python result_page.py <root> plan.json --out ../plan.html` shows the plan the same way (keep the page outside the root: inside it, `--apply` rewrites the page's paths too).
1. Rewrite the relation tables, rebuild the index and the project map (include the log folder). Count that every "Moved" row reaches a place that exists.
2. Make the project's own rules (CLAUDE.md, AGENTS.md) match the real folders and numbers.
3. Each archive folder gets a `moves.json` with only what came into it, and a README. To undo, use it backwards. If archived data was outside git, keep only the README in git.
4. Before the commit: git safety check is empty, and files whose only change is line endings are put back.
5. If you rewrote this skill or a project README, compare rule by rule with the last committed version. Rules lost while shortening only show up in that comparison.
6. Commit in groups: moves, path fixes, README and map. If other people's changes are mixed in, stage only this round's files, and `git add -p` inside shared files.

## 10. Where it breaks in other situations

| situation | what breaks | do |
|---|---|---|
| messy folder | the plan grows to hundreds of rows and nobody can check it | one top folder per round. Archive and rename in different rounds |
| big folder (tens of thousands of files) | one chat runs out of room, compresses, and forgets why things moved | read in parallel, move in one place: read-only subagents do inventory, affinity, name ideas and README drafts per top folder; the main session fixes the plan, moves and rewrites in one run (couplings across folders need one pair of eyes). Review with an independent agent |
| dynamic paths | rewriting and the existence check both miss them | search for them on their own. Run the same tool before and after and compare the results |
| shared repository | someone's branch brings the old path back | a commit with moves only, and a heads-up. No content edits while moving |
| case-only rename on Windows or macOS | "already exists" | `move_paths.py` goes through a temporary name. git may not record it (`core.ignorecase`): commit with `git mv -f old new` |
| big files and raw data | raw data changes or ends up in git | never edit raw data. Check the ignore list |
| keeping the old path alive for a while (junction, symlink) | the existence check passes the old path too | set an end date and remove it before checking |
| non-English names shared with a Mac | the same name in two Unicode forms (NFC, NFD) | `move_paths.py` matches both forms of the planned paths. Other tools compare as written: normalize to NFC if you compare by hand |
| deep folders on Windows | paths over 260 characters fail unless long paths are turned on. Claude's memory folder name repeats the whole project path, so it hits the limit first | keep the project root short, or turn on Windows long paths |
| non-English text in a Windows console | output and arguments come out broken | run scripts from files and print in UTF-8 (`python -X utf8` if needed) |
| files edited from a shell | `sed -i` or a plain `open("w")` changes line endings | keep the original line endings (the scripts here write bytes back as they were). Before a commit, put back files whose only change is line endings |

## Sources

- Cookiecutter Data Science: https://cookiecutter-data-science.drivendata.org/
- Anthropic claude-cookbooks (short top folder names): https://github.com/anthropics/claude-cookbooks
- openai-cookbook examples (short folders, long file names): https://github.com/openai/openai-cookbook/tree/main/examples
- Hugging Face transformers models/bert (files named "role_target"): https://github.com/huggingface/transformers/tree/main/src/transformers/models/bert
- Google Python style (no unfamiliar abbreviations): https://google.github.io/styleguide/pyguide.html
- Harvard Medical School file naming (40 to 50 characters, ISO dates): https://datamanagement.hms.harvard.edu/plan-design/file-naming-conventions
- Johnny.Decimal (no more than ten per level): https://johnnydecimal.com/
- AGENTS.md: https://agents.md/ | Claude Code memory: https://code.claude.com/docs/en/memory | llms.txt: https://llmstxt.org/
- How git guesses renames: https://chelseatroy.com/2020/05/09/question-how-does-git-detect-renames/
- Windows path length limit: https://learn.microsoft.com/en-us/windows/win32/fileio/maximum-file-path-limitation
- Unicode NFC and NFD: https://unicode.org/reports/tr15/

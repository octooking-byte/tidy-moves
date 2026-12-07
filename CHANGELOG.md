# Changelog

All notable changes to this project are listed here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and versions follow [Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.2.0] - 2026-12-07

### Changed
- **Breaking:** `rename_bare_names.py --undo` takes the same plan first: `python rename_bare_names.py plan.json --undo LOG.bare.json [--apply]`. The old form `--undo LOG` only prints the usage. The root and the names now come from the plan, not from the undo file, so a planted undo file cannot write in other folders or put back other words. It runs only on an undo file in the plan's `log_dir`, puts back only names the plan renamed and only where the new name still sits, and the dry run shows the lines it will write. After `--apply`, the printed undo command has the full path of the undo file.
- `move_paths.py`: the dry run shows up to three changed lines in each file, so a name rewritten by mistake shows before `--apply`. A line that looks like a key is hidden.

### Fixed
- `move_paths.py`: in a file outside the root, a `./` path that does not resolve next to that file (`py ./tests/run.py` in a shared `settings.json`) is no longer looked up from this project's root.
- `move_paths.py`: `Path(__file__).parent.parent` and `.absolute().parents[k]` are fixed after a move like `.resolve()` forms, and `"./data/x.csv"` or `.\data\x.csv` in scripts and text is rewritten like `data/x.csv`, unless a `data` sits next to a file below the root: that is the file's own (a notebook's `./data`), it keeps pointing there, and it follows that folder when the plan moves it. The dry run and `--apply` judge this from the same state.
- `move_paths.py` check: `./` and `.\` paths under `check_prefixes` are checked too, from the root or from the file's folder.
- `affinity.py --to-plan`: the plan also searches shell and PowerShell scripts, notebooks, `.ini` · `.cfg`, Dockerfiles, Makefiles, `.github/` workflows and `.claude/` hook scripts, but not `.claude/worktrees/` (other branches' copies).
- `result_page.py`: a plan page counts paths to rewrite only in the files the plan searches, and counts a file that will move from where it lands, as the dry run does.
- `project_map.py`: a CSV first row with a cell that is only a number, bare or in quotes (data, not a header), is not shown in the map, and neither is a line with a phone number, a resident ID, an email address, or an account number after an account word, also with a Korean ending right after it (`010-1234-5678로`). The whole line is checked before it is cut, and README table notes are checked the same way.
- `move_paths.py`: in files outside the root (plan key `outside`), a bare relative path such as `data/x.csv` or `ROOT / "data"` is no longer rewritten. It may belong to another project. Paths that name this project (`$CLAUDE_PROJECT_DIR/`, `~/`, the full project path, `./` and `../` links) still are.
- `rename_bare_names.py`: no longer renames inside files outside the root, and stops on a `log_dir` outside the root.
- `rename_bare_names.py`: with `log_dir`, `--apply` first writes an undo file that keeps only the changed spots, never a file's text. Two runs in one second keep both undo files.
- `rename_bare_names.py --undo`: a dry run until you add `--apply`. It stops on paths that leave the root or go through a link. A file it cannot read is listed, not a crash.
- `rename_bare_names.py`: a quoted name after a comma is renamed only inside `join(...)`, `joinpath(...)`, `resolve(...)` or `Path(...)`, and `ROOT / "name"` only in Python, so JSON keys, lists and dates stay. `"data\n"` is a word and a newline unless that entry exists. A name renamed two ways stops. Number names stay.
- `move_paths.py`: a longer name that starts with the old one stays in any alphabet (`메뉴판.csv` when `메뉴/` moves), and a backslash escape is not a folder.
- `move_paths.py`: virtual environments, `node_modules` and folder links are not searched, and `fix_file_roots` never edits a file behind a link or outside the root.
- `move_paths.py`: the undo plan is written before anything moves. A log folder or plan file inside a moved folder stops the plan. A file it cannot read after `--apply` is named in the log and the exit code is 1. A plan spelled with other capitals than the disk is listed.
- `move_paths.py`: a quoted `href`, `src` or `url()` link with a space in it is rewritten, and the check follows links in HTML, JS and CSS files too.
- `affinity.py --to-plan`: the plan also searches HTML, JS, TS, CSS, YAML, Vue and Svelte files.
- `find_traces.py`: a new path that holds the old one is not reported as an old path. A root with `[` in its name, or under a folder called `backups`, is searched.
- `project_map.py`: reads only the `moves.json` files in archive folders, skips rows it cannot read, and never takes a README line that looks like a key.
- `relation_table.py`: `text.replace(a, b)` is not a write, and only the table between the markers changes (line endings elsewhere stay).
- `result_page.py`: a case-only rename on Windows or macOS shows as done, not as a plan.
- `move_paths.py`: a case-only rename no longer stops as "new already taken" on macOS, and a path without `./` in a package's own config below the root (`package.json`, `tsconfig`, `Cargo.toml`, `pyproject.toml`, `dvc.yaml`) is counted as alike instead of being pointed at the root.
- `move_paths.py`, `rename_bare_names.py`: a name right after `@`, `~`, `$` or `:` is not a path (`@types/node`, `~assets/`), and a quoted word in a notebook (`df[\"data\"]`) stays.
- `move_paths.py`: a `./` path in a config file is read from the root only when nothing by that name sits or will sit next to the file, and never in `package.json`, `tsconfig.json`, `jsconfig.json` or compose files, so `packages/foo/lib` stays its own even before a build makes it. The dry run gives the same answer as `--apply`.
- `move_paths.py`: `node_modules`, `venv` and dot folders below a folder named in `search` stay shut.
- `move_paths.py`: a Korean or Japanese ending right after a Latin path (`data/raw에`) no longer hides the path, while a longer name on disk (`bgm素材/`) stays. A destination spelled with other capitals inside a moved folder stops the plan.
- `move_paths.py`: a log folder spelled with other capitals inside a moved folder stops the plan. A failed move leaves no plan copy in the log folder, unless moving back also failed: then the undo plan stays, and the message says how to use it. The check no longer calls `./x.js` for `x.ts`, or an `@/` or `~/` alias, a broken link.
- `rename_bare_names.py`: `", ".join([...])` glues words and is left alone. A file it cannot write is listed and the exit code is 1.
- `result_page.py`: darker grey text in light mode, a visible edge on the switch, the flow picture read out to screen readers, and a picture that scrolls on narrow screens.
- Screen messages added since 0.1.0 are translated with `--lang ko`.
- The README example was run again: 72 paths rewritten in 70 files (was 57 in 55, because HTML links were not searched).
- Every script answers `--help` and `-h` with its usage, and runs in isolated mode (`python -I`).
- 79 regression tests (140 in all). The link tests run on Windows through junctions.

## [0.1.0] - 2026-11-29

### Added
- The `tidy-moves` skill and nine scripts: `affinity.py`, `move_paths.py`, `rename_bare_names.py`, `find_traces.py`,
  `relation_table.py`, `project_map.py`, `tree_view.py`, `result_page.py` and `lang.py`.
- `result_page.py`: an HTML page of a tidy; `--apply` writes it next to the log. A flow chart of where the files went,
  the files moved, paths rewritten and broken paths, then before and after side by side, starting with only the changed files.
- `--lang ko | en` on every script: screen output, the move log and the result page in the user's language.
- Naming rule: folder names are written in the user's language; names a tool, host or web address looks for stay as they are.
- `docs/make_example.py`: builds market-web, the made-up web shop behind both README pictures.
- 61 regression tests, run on Windows (Python 3.8 and 3.12), macOS and Ubuntu (Python 3.12).

[Unreleased]: https://github.com/octooking-byte/tidy-moves/compare/v0.2.0...HEAD
[0.2.0]: https://github.com/octooking-byte/tidy-moves/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/octooking-byte/tidy-moves/releases/tag/v0.1.0

"""Regression tests. Each one builds a tiny project in a temp folder and runs the real tools on it.

Run from the repository root (standard library only):
    python -m unittest discover tests
"""
from pathlib import Path
import contextlib, io, json, os, re, stat, sys, tempfile, time, unicodedata, unittest

SCRIPTS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "skills", "tidy-moves", "scripts")
sys.path.insert(0, os.path.abspath(SCRIPTS))
import affinity, find_traces, lang, move_paths, project_map, relation_table, rename_bare_names, result_page, tree_view

SEARCH = ["**/*.py", "**/*.md", "**/*.json", "**/*.html", "**/*.ts", "**/*.yml", "**/Dockerfile", "**/*.ini", ".gitignore", ".claude/**/*.json"]


def run(fn, *argv):
    """Call a tool's main() and return (printed text, exit code)."""
    buf, code = io.StringIO(), None
    with contextlib.redirect_stdout(buf):
        try:
            code = fn(["tool", *argv])
        except SystemExit as e:
            code = e.code
    return buf.getvalue(), code


def link_dir(target, link):
    """A folder link: a symlink where allowed, else a Windows junction (needs no admin rights)."""
    try:
        os.symlink(target, link, target_is_directory=True); return True
    except (OSError, NotImplementedError):
        pass
    if os.name == "nt":
        import _winapi
        try:
            _winapi.CreateJunction(target, link); return True
        except OSError:
            pass
    return False


class Case(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="tm")
        self.addCleanup(tmp.cleanup)
        self.base = tmp.name
        self.root = os.path.join(self.base, "proj")

    def make(self, files, moves, plan_at=None, **plan):
        for rel, body in files.items():
            p = os.path.join(self.root, *rel.split("/"))
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, "wb") as f:
                f.write(body if isinstance(body, bytes) else body.encode("utf-8"))
        os.makedirs(self.root, exist_ok=True)
        self.plan = plan_at or os.path.join(self.base, "plan.json")
        self.dump(dict({"root": self.root, "moves": moves, "search": SEARCH}, **plan), self.plan)
        return self.plan

    @staticmethod
    def dump(obj, path):
        with open(path, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False)

    def read(self, rel):
        with open(os.path.join(self.root, *rel.split("/")), "rb") as f:
            return f.read().decode("utf-8")

    def exists(self, rel):
        return os.path.exists(os.path.join(self.root, *rel.split("/")))

    def apply(self, *more):
        return run(move_paths.main, self.plan, "--apply", *more)


class RootMath(Case):
    def test_parents_index_grows_with_depth(self):
        self.make({"tools/a/b/x.py": "from pathlib import Path\nROOT = Path(__file__).resolve().parents[3]\n"},
                  [["tools/a/b/x.py", "tools/a/b/c/x.py"]], fix_file_roots=True)
        self.apply()
        self.assertIn("parents[4]", self.read("tools/a/b/c/x.py"))

    def test_climb_inside_a_moved_package_stays(self):
        self.make({"tools/pkg/sub/x.py": "from pathlib import Path\nPKG = Path(__file__).resolve().parent.parent\nROOT = Path(__file__).resolve().parents[3]\n"},
                  [["tools/pkg", "tools/v2/pkg"]], fix_file_roots=True)
        self.apply()
        t = self.read("tools/v2/pkg/sub/x.py")
        self.assertIn("PKG = Path(__file__).resolve().parent.parent", t)
        self.assertIn("parents[4]", t)


class WhatCountsAsAPath(Case):
    def test_plan_inside_the_root_is_not_rewritten(self):
        root = os.path.join(self.base, "proj")
        self.make({"data/shops/a.csv": "x\n", "x.py": 'open("data/shops/a.csv")\n'}, [["data/shops", "data/stores"]],
                  plan_at=os.path.join(root, "plan.json"))
        self.apply()
        self.assertIn('"data/shops"', self.read("plan.json"))
        self.assertIn("data/stores", self.read("x.py"))

    def test_bare_name_only_as_a_path_piece(self):
        self.make({"app/settings/a.txt": "x\n", "n.md": "~/.claude/settings.json\nfrom django.conf import settings\nother/settings/x\n",
                   "y.py": 'DATA = ROOT / "settings"\nQ = "settings/a.txt"\n'}, [["app/settings", "app/config"]])
        self.apply(); run(rename_bare_names.main, self.plan, "--apply")
        n, y = self.read("n.md"), self.read("y.py")
        for kept in ("settings.json", "import settings", "other/settings/x"):
            self.assertIn(kept, n)
        self.assertIn('"config"', y); self.assertIn('"config/a.txt"', y)

    def test_one_part_name_keeps_json_keys_and_subscripts(self):
        self.make({"scripts/x.js": "1\n", "package.json": '{"scripts": {"build": "vite build"}, "main": "scripts/x.js"}\n',
                   "a.py": 'row["scripts"]\nd = {"scripts": 1}\n'}, [["scripts", "tools"]])
        self.apply()
        j = self.read("package.json")
        self.assertIn('"scripts": {', j); self.assertIn('"tools/x.js"', j)
        self.assertIn('row["scripts"]', self.read("a.py"))

    def test_number_name_keeps_dates_and_values(self):
        self.make({"2024/a.jpg": "x", "n.md": "Shot on 2024/11/27.\n", "m.json": '{"year": "2024"}\n'}, [["2024", "archive/2024"]])
        self.apply()
        self.assertIn("2024/11/27", self.read("n.md")); self.assertIn('"2024"', self.read("m.json"))

    def test_links_are_read_from_the_file_that_holds_them(self):
        self.make({"notes.md": "n\n", "sub/index.md": "[n](notes.md)\n", "sub/notes.md": "s\n", "index.html": "i",
                   "blog/post.html": '<a href="index.html">x</a>\n', "blog/index.html": "b", "img/a.png": "p",
                   "docs/guide.md": "![x](img/a.png)\n", "docs/img/a.png": "p"},
                  [["notes.md", "archive/notes.md"], ["index.html", "web/index.html"], ["img", "assets"]])
        self.apply()
        self.assertEqual(self.read("sub/index.md"), "[n](notes.md)\n")
        self.assertIn('href="index.html"', self.read("blog/post.html"))
        self.assertIn("](img/a.png)", self.read("docs/guide.md"))

    def test_paths_outside_the_root_stop_the_plan(self):
        for bad in (["a/f.txt", "../escape.txt"], ["../out.txt", "a/g.txt"], ["a/f.txt", "a/../../x.txt"],
                    ["a/f.txt", "C:/x/f.txt"], ["a/f.txt", "/f.txt"], ["a/f.txt", "~/f.txt"], ["a/f.txt", "."],
                    ["a/f.txt", "a/./g.txt"], ["a/f.txt", "a//g.txt"], ["a/f.txt", "b/../g.txt"]):
            self.make({"a/f.txt": "1"}, [bad])
            _, code = run(move_paths.main, self.plan, "--apply")
            self.assertIn("inside the root", str(code))
            self.assertEqual(self.read("a/f.txt"), "1")
        self.assertFalse(os.path.exists(os.path.join(self.base, "escape.txt")))

    def test_logs_never_hold_the_home_folder(self):
        hook = os.path.join(self.base, "hook.py")
        Path(hook).write_text('X = "$CLAUDE_PROJECT_DIR/a/f.txt"\n', encoding="utf-8")
        self.make({"a/f.txt": "1"}, [["a/f.txt", "b/f.txt"]], log_dir="logs", outside=[hook])
        self.apply()
        home = os.path.expanduser("~").replace(chr(92), "/").lower()
        for f in os.listdir(os.path.join(self.root, "logs")):
            text = self.read("logs/" + f).replace(chr(92) * 2, "/").replace(chr(92), "/").lower()
            self.assertNotIn(home, text, f)
        self.assertIn('/b/f.txt"', Path(hook).read_text(encoding="utf-8"))

    def test_outside_files_change_only_paths_that_name_this_project(self):
        hook = os.path.join(self.base, "hook.py")
        Path(hook).write_text('A = "a/f.txt"\nB = "$CLAUDE_PROJECT_DIR/a/f.txt"\nC = ROOT / "a" / "f.txt"\n', encoding="utf-8")
        note = os.path.join(self.base, "note.md")
        Path(note).write_text("[f](proj/a/f.txt)\n", encoding="utf-8")
        self.make({"a/f.txt": "1"}, [["a/f.txt", "b/f.txt"]], outside=[hook, note])
        self.apply()
        h = Path(hook).read_text(encoding="utf-8")
        self.assertIn('A = "a/f.txt"', h)                       # may be another project's a/f.txt
        self.assertIn('C = ROOT / "a" / "f.txt"', h)            # ROOT there may be another project's root
        self.assertIn('B = "$CLAUDE_PROJECT_DIR/b/f.txt"', h)   # names this project: changed
        self.assertEqual(Path(note).read_text(encoding="utf-8"), "[f](proj/b/f.txt)\n")   # a link read from the file itself

    def test_log_dir_outside_the_root_and_a_home_root_stop_the_plan(self):
        self.make({"a/f.txt": "1"}, [["a/f.txt", "b/f.txt"]], log_dir="../logs")
        _, code = run(move_paths.main, self.plan, "--apply")
        self.assertIn("inside the root", str(code)); self.assertEqual(self.read("a/f.txt"), "1")
        self.dump({"root": os.path.expanduser("~"), "moves": [["a/f.txt", "b/f.txt"]]}, self.plan)
        _, code = run(move_paths.main, self.plan, "--apply")
        self.assertIn("home folder", str(code))

    def test_a_link_inside_the_root_that_points_outside_stops_the_plan(self):
        self.make({"a/f.txt": "1"}, [["a/f.txt", "door/f.txt"]])
        os.makedirs(os.path.join(self.base, "elsewhere"))
        if not link_dir(os.path.join(self.base, "elsewhere"), os.path.join(self.root, "door")):
            self.skipTest("this system does not allow a folder link here")
        _, code = run(move_paths.main, self.plan, "--apply")
        self.assertIn("inside the root", str(code))
        self.assertEqual(os.listdir(os.path.join(self.base, "elsewhere")), [])

    def test_a_long_unclosed_list_of_strings_stays_fast(self):
        big = "X = os.path.join(ROOT, " + ", ".join(['"a"'] * 20000) + chr(10)
        self.make({"a/f.txt": "1", "x.py": big}, [["a/f.txt", "b/f.txt"]])
        t = time.time()
        run(move_paths.main, self.plan)
        self.assertLess(time.time() - t, 20)   # it took minutes when the comma chain retried from every item

    def test_dry_run_counts_the_links_a_moved_file_holds(self):
        self.make({"notes/n.md": "[v](../app/x.py)\n", "app/x.py": "1"}, [["notes", "docs/notes"]], log_dir="logs")
        dry, _ = run(move_paths.main, self.plan)
        self.assertIn("path strings: 1 in 1 files", dry)   # the same count --apply rewrites
        self.apply()
        self.assertEqual(self.read("docs/notes/n.md"), "[v](../../app/x.py)\n")

    def test_glued_pieces_only_from_a_root_like_name(self):
        self.make({"data/x.csv": "1", "a.py": 'import os\nfrom pathlib import Path\nROOT = Path(__file__).resolve().parent\n'
                   'H = Path.home() / "data" / "x.csv"\nC = os.path.join(CACHE, "data")\nG = cfg.get("dir", "data")\nR = ROOT / "data" / "x.csv"\n'},
                  [["data", "store"]])
        self.apply()
        t = self.read("a.py")
        for kept in ('Path.home() / "data"', 'join(CACHE, "data")', 'get("dir", "data")'):
            self.assertIn(kept, t)
        self.assertIn('ROOT / "store"', t)

    def test_nfd_text_is_matched(self):
        nfd = unicodedata.normalize("NFD", "자료")
        self.make({"자료/a.csv": "1", "n.md": f"`{nfd}/a.csv`\n"}, [["자료", "data"]])
        self.apply()
        self.assertIn("`data/a.csv`", self.read("n.md"))


class OtherPathForms(Case):
    def test_quoted_project_dir_hook(self):
        hook = {"hooks": {"Stop": [{"hooks": [{"type": "command", "command": 'python "$CLAUDE_PROJECT_DIR"/.claude/hooks/x.py'}]}]}}
        self.make({".claude/hooks/x.py": "1\n", ".claude/settings.json": json.dumps(hook)}, [[".claude/hooks/x.py", ".claude/hooks/sub/x.py"]])
        self.apply()
        self.assertIn("hooks/sub/x.py", self.read(".claude/settings.json"))
        out, _ = run(find_traces.main, self.root, self.plan, "--claude-home", os.path.join(self.base, "home"))
        self.assertIn("a script that is not there: 0", out)

    def test_anchor_and_query_survive(self):
        self.make({"docs/a.md": "a", "css/site.css": "c", "pages/p.md": "[x](../docs/a.md#sec)\n", "pages/p.html": '<link href="../css/site.css?v=3">\n'},
                  [["docs/a.md", "guide/a.md"], ["css", "styles"]])
        self.apply()
        self.assertIn("../guide/a.md#sec", self.read("pages/p.md"))
        self.assertIn("../styles/site.css?v=3", self.read("pages/p.html"))

    def test_extensionless_ts_import(self):
        self.make({"lib/util.ts": "export const u = 1\n", "app/main.ts": "import {u} from '../lib/util'\n"}, [["lib/util.ts", "core/util.ts"]])
        self.apply()
        self.assertIn("'../core/util'", self.read("app/main.ts"))

    def test_dot_slash_in_config_files(self):
        self.make({"src/a.ts": "1", "app/x.txt": "1", "web/i.html": "1", "tsconfig.json": '{"baseUrl": "./src", "paths": {"@/*": ["./src/*"]}}\n',
                   "Dockerfile": "COPY ./app/ /srv/app/\n", ".github/workflows/ci.yml": "      working-directory: ./web\n"},
                  [["src", "source"], ["app", "server"], ["web", "site"]], search=["**/*.json", "**/Dockerfile", ".github/**/*.yml"])
        self.apply()
        self.assertIn('"./source"', self.read("tsconfig.json")); self.assertIn("./source/*", self.read("tsconfig.json"))
        self.assertIn("./server/", self.read("Dockerfile")); self.assertIn("./site", self.read(".github/workflows/ci.yml"))

    def test_workspace_folder_and_anchored_gitignore(self):
        self.make({"src/main.py": "1", "data/keep.csv": "1", ".vscode/launch.json": '{"program": "${workspaceFolder}/src/main.py"}\n',
                   ".gitignore": "data/*\n!/data/keep.csv\n"},
                  [["src/main.py", "app/main.py"], ["data/keep.csv", "data/kept/keep.csv"]], search=[".vscode/*.json", ".gitignore"])
        self.apply()
        self.assertIn("${workspaceFolder}/app/main.py", self.read(".vscode/launch.json"))
        self.assertIn("!/data/kept/keep.csv", self.read(".gitignore"))

    def test_bom_files(self):
        self.make({"a.py": "\ufeffx = 1\n".encode("utf-8")}, [])
        with open(self.plan, "rb") as f:
            raw = f.read()
        with open(self.plan, "wb") as f:
            f.write(b"\xef\xbb\xbf" + raw)
        out, _ = run(move_paths.main, self.plan, "--check")
        self.assertIn("syntax errors 0", out)

    def test_percent_encoded_link(self):
        self.make({"my docs/a.md": "a", "i.md": "[x](my%20docs/a.md)\n[y](<my docs/a.md>)\n"}, [["my docs", "my files"]])
        self.apply()
        self.assertIn("my%20files/a.md", self.read("i.md"))


class PlanSafety(Case):
    def test_moves_that_build_on_each_other_stop(self):
        self.make({"x/a.csv": "1", "y/b.csv": "2", "k.py": 'open("x/a.csv")\n'}, [["x", "y/x"], ["y", "z"]])
        out, code = self.apply()
        self.assertTrue(code); self.assertTrue(self.exists("x/a.csv")); self.assertIn("lands in a moved place 1", out)

    def test_failed_move_is_rolled_back(self):
        self.make({"one.txt": "1", "two.txt": "2", "blocker": "a file, not a folder", "k.md": "`one.txt`\n"},
                  [["one.txt", "dir1/one.txt"], ["two.txt", "blocker/two.txt"]])
        _, code = self.apply()
        self.assertIn("Moved back", str(code)); self.assertTrue(self.exists("one.txt")); self.assertEqual(self.read("k.md"), "`one.txt`\n")

    @unittest.skipUnless(os.name == "nt", "Windows refuses to move a file another program holds open")
    def test_file_held_open_is_rolled_back(self):
        self.make({"a.txt": "1", "b.txt": "2", "k.md": "`a.txt` `b.txt`\n"}, [["a.txt", "x/a.txt"], ["b.txt", "x/b.txt"]])
        with open(os.path.join(self.root, "b.txt"), "rb"):
            _, code = self.apply()
        self.assertIn("Moved back", str(code)); self.assertTrue(self.exists("a.txt")); self.assertEqual(self.read("k.md"), "`a.txt` `b.txt`\n")

    def test_exclude_word_is_a_whole_name(self):
        self.make({"old/a.md": "`src/b.py`\n", "folder/b.md": "`src/b.py`\n", "src/b.py": "1\n"}, [["src/b.py", "lib/b.py"]], exclude=["old"])
        self.apply()
        self.assertIn("src/b.py", self.read("old/a.md")); self.assertIn("lib/b.py", self.read("folder/b.md"))

    def test_pile_is_warned_before_and_logged_after(self):
        self.make(dict({f"misc/f{i}.py": "1\n" for i in range(45)}, **{"src/orders/a/b/keep.py": "1\n"}),
                  [[f"misc/f{i}.py", f"src/orders/f{i}.py"] for i in range(45)], log_dir="docs/moves", title="pile")
        dry, _ = run(move_paths.main, self.plan)
        self.assertIn("would hold more than 40", dry)
        self.apply()
        log = self.read("docs/moves/" + [x for x in os.listdir(os.path.join(self.root, "docs", "moves")) if x.endswith(".md")][0])
        for part in ("## Before and after", "Piled up by this plan", "src/orders/"):
            self.assertIn(part, log)


class Logs(Case):
    def test_two_runs_two_logs_and_undo(self):
        self.make({"a.md": "a", "b.md": "b", "k.md": "`a.md` `b.md`\n"}, [["a.md", "x/a.md"]], log_dir="docs/moves", title="t")
        self.apply()
        with open(self.plan, encoding="utf-8") as f:
            cfg = json.load(f)
        cfg["moves"] = [["b.md", "x/b.md"]]; self.dump(cfg, self.plan)
        self.apply()
        logs = os.path.join(self.root, "docs", "moves")
        self.assertEqual(len([f for f in os.listdir(logs) if f.endswith(".md")]), 2)
        for f in os.listdir(logs):   # a log never holds the absolute path: it names the user
            with open(os.path.join(logs, f), encoding="utf-8") as h:
                self.assertNotIn(self.base, h.read().replace("\\\\", "\\"))
        undo = sorted(f for f in os.listdir(logs) if f.endswith(".undo.json"))[-1]
        run(move_paths.main, os.path.join(logs, undo), "--apply")
        self.assertTrue(self.exists("b.md")); self.assertIn("`b.md`", self.read("k.md"))

    def test_map_follows_a_file_archived_restored_and_moved_again(self):
        self.make({"docs/a.md": "a"}, [])
        os.makedirs(os.path.join(self.root, "docs", "moves"))
        for i, mv in enumerate([["a.md", "old/a.md"], ["old/a.md", "a.md"], ["a.md", "docs/a.md"]]):
            self.dump({"moves": [mv]}, os.path.join(self.root, "docs", "moves", f"2026010{i}_000000_t.json"))
        run(project_map.main, self.root)
        t = self.read("PROJECT_MAP.md")
        self.assertIn("| `a.md` | `docs/a.md` |", t); self.assertNotIn("not found", t)


class GeneratedDocs(Case):
    def test_map_notes_never_copy_a_key(self):
        self.make({"keys.txt": "sk-live-abcdefgh12345\n", ".env.txt": "DB_PASSWORD=hunter2\n", "cfg.py": "# api_key = 'x9'\n",
                   "plan.txt": "Weekly plan for the shop\n"}, [])
        run(project_map.main, self.root)
        t = self.read("PROJECT_MAP.md")
        for leak in ("sk-live", "hunter2", "api_key"):
            self.assertNotIn(leak, t)
        self.assertIn("Weekly plan for the shop", t)

    def test_relation_table_and_map(self):
        self.make({"scripts/1_fetch/get.py": 'from pathlib import Path\nROOT = Path(__file__).resolve().parents[2]\n'
                   'OUT = ROOT / "data" / "processed" / "1_shops"\n(OUT / "l.json").write_text("[]")\n',
                   "data/processed/1_shops/l.json": "[]",
                   "scripts/README.md": "# s\n<!-- tidy-moves:tools start -->\n<!-- tidy-moves:tools end -->\n"}, [])
        run(relation_table.main, self.root, "--tools", "scripts", "--data", "data/processed", "--write", "scripts/README.md")
        self.assertIn("| `1_fetch` | **1_shops** |", self.read("scripts/README.md"))
        run(project_map.main, self.root)
        t = self.read("PROJECT_MAP.md")
        self.assertNotIn("_Made by", t); self.assertNotIn(self.root, t); self.assertNotIn(self.root.replace("\\", "/"), t)


class ClaudeSetup(Case):
    def test_only_this_projects_memory_is_read(self):
        self.make({"docs/x.md": "1"}, [])
        home = os.path.join(self.base, "h")
        mine = re.sub(r"[^A-Za-z0-9]", "-", self.root)
        for folder, body in (("OTHER", "- docs/zzz.md\n"), (mine, "- docs/yyy.md\n")):
            d = os.path.join(home, "projects", folder, "memory")
            os.makedirs(d)
            with open(os.path.join(d, "m.md"), "w", encoding="utf-8") as f:
                f.write(body)
        out, _ = run(find_traces.main, self.root, "--claude-home", home)
        self.assertIn("yyy", out); self.assertNotIn("zzz", out)

    def test_top_folder_rename_is_found_in_hook_code_and_custom_memory(self):
        self.make({"tools/x.py": "1", "readme.md": "tools stays a word here"}, [])
        home = os.path.join(self.base, "h2"); mem = os.path.join(self.base, "mem")
        os.makedirs(os.path.join(home, "hooks")); os.makedirs(mem); os.makedirs(os.path.join(self.root, ".claude"))
        with open(os.path.join(home, "hooks", "guard.py"), "w", encoding="utf-8") as f:
            f.write('SHOP = r"C:/work/shop"\nSCRIPT = SHOP + "/tools/x.py"\nWORD = "tools"\n')
        with open(os.path.join(mem, "notes.md"), "w", encoding="utf-8") as f:
            f.write("- run tools/x.py\n")
        with open(os.path.join(self.root, ".claude", "settings.local.json"), "w", encoding="utf-8") as f:
            json.dump({"autoMemoryDirectory": mem}, f)
        plan = os.path.join(self.base, "top.json")
        with open(plan, "w", encoding="utf-8") as f:
            json.dump({"root": self.root, "moves": [["tools", "04_tools", "close the gap"]]}, f)
        out, _ = run(find_traces.main, self.root, plan, "--claude-home", home)
        self.assertIn("still holds an old path from the plan: 2", out)
        self.assertIn("guard.py: tools  ->  04_tools", out.replace("\\", "/"))
        self.assertIn("notes.md: tools  ->  04_tools", out.replace("\\", "/"))


class BareNames(Case):
    def test_rename_in_place_fixes_joined_piece(self):
        self.make({"old/a.csv": "1", "x.py": 'p = ROOT / "old" / "a.csv"' + chr(10)}, [["old", "new"]])
        run(rename_bare_names.main, self.plan, "--apply")
        self.assertIn('ROOT / "new" / "a.csv"', self.read("x.py"))

    def test_move_under_another_folder_is_not_cut_to_its_last_name(self):
        self.make({"old/a.csv": "1", "x.py": 'p = ROOT / "old" / "a.csv"' + chr(10)}, [["old", "base/new"]])
        out, _ = run(rename_bare_names.main, self.plan, "--apply")
        self.assertIn('ROOT / "old" / "a.csv"', self.read("x.py"))
        self.assertIn("moved under another folder", out)

    def test_files_outside_the_root_are_left_alone(self):
        hook = os.path.join(self.base, "other_hook.py")
        Path(hook).write_text('p = ROOT / "old" / "a.csv"\n', encoding="utf-8")
        self.make({"old/a.csv": "1", "x.py": 'p = ROOT / "old" / "a.csv"\n'}, [["old", "new"]], outside=[hook])
        out, _ = run(rename_bare_names.main, self.plan, "--apply")
        self.assertIn('"new"', self.read("x.py"))
        self.assertEqual(Path(hook).read_text(encoding="utf-8"), 'p = ROOT / "old" / "a.csv"\n')
        self.assertIn("outside the root: 1 places left alone", out)

    def test_apply_writes_an_undo_file_that_puts_texts_back(self):
        before = 'p = ROOT / "old" / "a.csv"\r\nq = "old/b.csv"\r\n'
        self.make({"old/a.csv": "1", "x.py": before, "y.py": 'r = "old/c.csv"\n'}, [["old", "new"]], log_dir="logs")
        out, _ = run(rename_bare_names.main, self.plan, "--apply")
        self.assertNotIn('"old', self.read("x.py"))
        logs = [f for f in os.listdir(os.path.join(self.root, "logs")) if f.endswith(".bare.json")]
        self.assertEqual(len(logs), 1)
        self.assertNotIn("ROOT", self.read("logs/" + logs[0]))   # the undo file keeps spots only, never a file's text
        with open(os.path.join(self.root, "y.py"), "a", encoding="utf-8") as f:   # edited after --apply: undo must not clobber it
            f.write("# later\n")
        log = os.path.join(self.root, "logs", logs[0])
        out, _ = run(rename_bare_names.main, self.plan, "--undo", log)   # without --apply it only shows the folder, the files and the lines
        self.assertIn("undo dry run", out); self.assertIn('"new"', self.read("x.py"))
        self.assertIn('p = ROOT / "old" / "a.csv"', out)
        _, code = run(rename_bare_names.main, self.plan, "--undo", log, "--apply")
        self.assertEqual(self.read("x.py"), before)   # bytes as they were, CRLF kept
        self.assertIn("# later", self.read("y.py"))
        self.assertEqual(code, 1)

    def test_undo_file_and_log_dir_never_reach_outside_the_root(self):
        self.make({"old/a.csv": "1", "x.py": 'q = "old/b.csv"\n'}, [["old", "new"]], log_dir="../logs")
        _, code = run(rename_bare_names.main, self.plan, "--apply")
        self.assertIn("outside the root", str(code))
        self.assertIn('"old/b.csv"', self.read("x.py"))
        victim = os.path.join(self.base, "victim.txt")
        Path(victim).write_bytes(b"mine\n")   # the planted log knows this file's text: only the path checks stop it
        logs = os.path.join(self.root, "logs"); os.makedirs(logs)
        after = rename_bare_names.digest("mine\n")
        for root, rel in (("../../elsewhere", "../victim.txt"), ("..", "../victim.txt"), ("..", victim), ("..", "a/../../victim.txt")):
            bad = os.path.join(logs, "planted.bare.json")
            self.dump({"root": root, "files": {rel: {"before": "owned\n", "after": after}}}, bad)
            _, code = run(rename_bare_names.main, self.plan, "--undo", bad, "--apply")
            self.assertIn("[stop]", str(code))
        self.assertEqual(Path(victim).read_bytes(), b"mine\n")

    def test_bare_undo_takes_the_root_from_the_plan_not_the_undo_file(self):
        self.make({"x.py": "1"}, [["old", "new"]], log_dir="logs")
        victim = os.path.join(self.base, "victim.txt")
        Path(victim).write_bytes(b"new\n")   # the planted file says its root is the folder above, where victim.txt sits
        logs = os.path.join(self.root, "logs"); os.makedirs(logs)
        bad = os.path.join(logs, "planted.bare.json")
        self.dump({"root": "../..", "files": {"victim.txt": {"after": rename_bare_names.digest("new\n"), "spots": [[0, "new", "old"]]}}}, bad)
        run(rename_bare_names.main, self.plan, "--undo", bad, "--apply")
        self.assertEqual(Path(victim).read_bytes(), b"new\n")

    def test_bare_undo_stops_on_an_undo_file_outside_the_plans_log_dir(self):
        self.make({"old/a.csv": "1", "x.py": 'p = ROOT / "old"\n'}, [["old", "new"]], log_dir="logs")
        run(rename_bare_names.main, self.plan, "--apply")
        log = [f for f in os.listdir(os.path.join(self.root, "logs")) if f.endswith(".bare.json")][0]
        os.makedirs(os.path.join(self.root, "other"))
        moved = os.path.join(self.root, "other", log)
        os.replace(os.path.join(self.root, "logs", log), moved)
        _, code = run(rename_bare_names.main, self.plan, "--undo", moved, "--apply")
        self.assertIn("[stop]", str(code)); self.assertEqual(self.read("x.py"), 'p = ROOT / "new"\n')

    def test_bare_undo_puts_back_only_the_plans_renames(self):
        self.make({"old/a.csv": "1", "x.py": 'p = ROOT / "old"\n'}, [["old", "new"]], log_dir="logs")
        run(rename_bare_names.main, self.plan, "--apply")
        log = os.path.join(self.root, "logs", [f for f in os.listdir(os.path.join(self.root, "logs")) if f.endswith(".bare.json")][0])
        with open(log, encoding="utf-8") as f:
            data = json.load(f)
        data["files"]["x.py"]["spots"] = [[s[0], s[1], "other_name"] for s in data["files"]["x.py"]["spots"]]
        self.dump(data, log)
        _, code = run(rename_bare_names.main, self.plan, "--undo", log, "--apply")
        self.assertIn("[stop]", str(code)); self.assertEqual(self.read("x.py"), 'p = ROOT / "new"\n')

    def test_bare_undo_leaves_a_file_whose_spot_no_longer_holds_the_new_name(self):
        self.make({"x.py": 'p = ROOT / "new"\n'}, [["old", "new"]], log_dir="logs")
        logs = os.path.join(self.root, "logs"); os.makedirs(logs)
        bad = os.path.join(logs, "planted.bare.json")   # right file and pair, wrong place: it would cut into "p = "
        self.dump({"root": "..", "files": {"x.py": {"after": rename_bare_names.digest('p = ROOT / "new"\n'), "spots": [[0, "new", "old"]]}}}, bad)
        out, code = run(rename_bare_names.main, self.plan, "--undo", bad, "--apply")
        self.assertEqual(self.read("x.py"), 'p = ROOT / "new"\n'); self.assertIn("changed since, left as it is: x.py", out)

class OutputLanguage(Case):
    def tearDown(self):
        lang.CODE = "en"
        super().tearDown()

    def test_lang_flag_is_taken_out_of_argv(self):
        argv = ["tree_view.py", "root", "--lang", "ko", "--depth", "2"]
        self.assertEqual(lang.pick(argv), "ko")
        self.assertEqual(argv, ["tree_view.py", "root", "--depth", "2"])

    def test_lines_are_translated_and_paths_kept(self):
        lang.CODE = "ko"
        self.assertEqual(lang.text("plan: 3 moves, no conflicts"), "옮길 표: 3건, 충돌 없음")
        self.assertEqual(lang.text("check: syntax errors 0 | missing paths 1"), "검사: 문법 오류 0 | 없는 경로 1")
        self.assertIn("misc/   3   이름만으로는", lang.text("misc/   3   !! name says nothing"))
        lang.CODE = "en"
        self.assertEqual(lang.text("plan: 3 moves, no conflicts"), "plan: 3 moves, no conflicts")

    def test_every_translation_keeps_every_captured_piece(self):
        for pat, rep in lang.KO:   # a dropped \1 loses a number or a path from the line
            groups = re.compile(pat if isinstance(pat, str) else pat.pattern).groups
            self.assertFalse([c for c in rep if ord(c) < 32], pat)
            self.assertEqual({int(x) for x in re.findall(r"\\(\d)", rep)}, set(range(1, groups + 1)), pat)
        lang.CODE = "ko"
        self.assertEqual(lang.text("      line 4: p = 1"), "      4번째 줄: p = 1")
        self.assertIn("2개", lang.text("undo dry run: would put back 2 files. Read the folder above, then add --apply."))

    def test_move_log_follows_the_language(self):
        self.make({"a/x.md": "1", "README.md": "see a/x.md" + chr(10)}, [["a/x.md", "b/x.md", "why"]], log_dir="logs", title="t")
        lang.CODE = "ko"
        run(move_paths.main, self.plan, "--apply")
        log = [f for f in os.listdir(os.path.join(self.root, "logs")) if f.endswith(".md")][0]
        t = self.read("logs/" + log)
        self.assertIn("# 옮김 기록: t", t); self.assertIn("## 정리 전과 후", t); self.assertNotIn("## Before and after", t)


class ResultPage(Case):
    def test_apply_writes_a_page_with_both_columns(self):
        self.make({"misc/cart.py": "1", "app/orders/order.py": "1", "README.md": "run misc/cart.py" + chr(10)},
                  [["misc/cart.py", "app/orders/cart.py", "names order files"]], log_dir="logs", title="t")
        out, _ = run(move_paths.main, self.plan, "--apply")
        self.assertIn("page -> logs/", out.replace(chr(92), "/"))
        page = [f for f in os.listdir(os.path.join(self.root, "logs")) if f.endswith(".html")][0]
        h = self.read("logs/" + page)
        self.assertIn("cart.py", h); self.assertIn("came from misc/", h); self.assertIn("moved to app/orders/", h)
        self.assertIn("1 path rewritten", h); self.assertIn("log of this run", h)

    def test_run_page_has_flow_chart_numbers_and_changed_only_on(self):
        self.make({"misc/a.py": "1", "misc/b.py": "1", "app/x.py": "1", "README.md": "run misc/a.py" + chr(10)},
                  [["misc/a.py", "app/a.py", "r"], ["misc/b.py", "app/b.py", "r"]], log_dir="logs", title="t")
        run(move_paths.main, self.plan, "--apply")
        page = [f for f in os.listdir(os.path.join(self.root, "logs")) if f.endswith(".html")][0]
        h = self.read("logs/" + page)
        self.assertEqual(h.count('<path class="band"'), 1)   # two files, one folder-to-folder band
        self.assertIn("misc/ → app/: 2 files", h)
        self.assertIn('<b>2</b><span>files moved</span>', h); self.assertIn("broken paths", h)
        self.assertIn('id="only" checked', h); self.assertIn('<li class="dir hot">', h)

    def test_plan_not_applied_yet_is_shown_as_a_plan(self):
        self.make({"misc/cart.py": "1", "app/orders/order.py": "1"}, [["misc/cart.py", "app/orders/cart.py", "why"]])
        out = os.path.join(self.base, "p.html")
        result_page.write(self.root, self.plan, out)
        h = Path(out).read_text(encoding="utf-8")
        self.assertIn("tidy plan", h); self.assertIn("to be moved to app/orders/", h); self.assertTrue(os.path.exists(os.path.join(self.root, "misc", "cart.py")))

    def test_folder_view_lists_file_names_and_folds_long_folders(self):
        self.make(dict({"README.md": "1"}, **{f"pile/f{i:02}.txt": "x" for i in range(45)}), [])
        out = os.path.join(self.base, "f.html")
        result_page.write(self.root, None, out)
        h = Path(out).read_text(encoding="utf-8")
        self.assertIn("folder structure", h); self.assertIn("f00.txt", h); self.assertIn("33 more", h); self.assertIn("45 files in one folder", h)

class Candidates(Case):
    FILES = {
        "src/orders/cart/cart_view.py": '"""cart checkout order basket"""\nimport cart_total\n',
        "src/orders/cart/cart_total.py": '"""cart order quantity basket total"""\n',
        "src/billing/invoice/invoice_send.py": '"""invoice payment refund charge card"""\nimport invoice_pdf\n',
        "src/billing/invoice/invoice_pdf.py": '"""invoice pdf payment charge receipt"""\n',
        "misc/refund_job.py": '"""refund payment card charge invoice"""\nimport invoice_pdf\nimport invoice_send\n',
        "misc/notes.csv": "x,y\n1,2\n",
        "misc/invoice_payment_refund.csv": "invoice,payment,refund,charge,card\n",
        "README.md": "# Project\n",
    }

    def rows(self):
        self.make(self.FILES, [])
        self.cand = os.path.join(self.base, "cand.json")
        run(affinity.main, self.root, "--depth", "2", "--candidates", self.cand)
        with open(self.cand, encoding="utf-8") as f:
            return {r["file"]: r for r in json.load(f)["rows"]}

    def test_strong_candidate_goes_next_to_the_files_it_names(self):
        r = self.rows()["misc/refund_job.py"]
        self.assertEqual(r["tier"], "strong")
        self.assertEqual(r["to"], "src/billing/invoice/refund_job.py")

    def test_no_file_type_into_a_folder_that_does_not_hold_it(self):
        rows = self.rows()   # no folder holds .csv, so even a csv full of billing words is left for a person
        for name in ("misc/notes.csv", "misc/invoice_payment_refund.csv"):
            self.assertEqual((rows[name]["tier"], rows[name]["to"]), ("unsure", None))

    def test_top_level_files_and_vague_folders_are_never_destinations(self):
        rows = self.rows()
        self.assertNotIn("README.md", rows)
        self.assertFalse([r for r in rows.values() if r["to"] and r["to"].startswith("misc/")])

    def test_accepted_rows_become_a_plan_that_runs(self):
        self.rows()
        plan = os.path.join(self.base, "plan2.json")
        out, _ = run(affinity.main, "--to-plan", self.cand, "--tiers", "strong", "--out", plan)
        self.assertIn("1 moves", out)
        run(move_paths.main, plan, "--apply")
        self.assertTrue(self.exists("src/billing/invoice/refund_job.py"))


class LonelyFiles(Case):
    """A script that sits almost alone shares only code words (path, root, parent) with other folders."""
    HEAD = 'from pathlib import Path\nROOT = Path(__file__).resolve().parent.parent\n'
    FILES = {
        "app/orders/cart.py": '"""cart order basket quantity"""\n',
        "app/orders/checkout.py": '"""cart order checkout basket"""\nimport cart\n',
        "tests/test_cart.py": HEAD + 'DATA = ROOT / "data"\n',
        "tests/test_checkout.py": HEAD + 'OUT = ROOT / "out"\n',
        "tests/test_stock.py": HEAD + 'LOG = ROOT / "log"\n',
        "scripts/seed_db.py": HEAD + 'SEED = ROOT / "seed.json"\n',
    }

    def candidates(self, files):
        self.make(files, [])
        cand = os.path.join(self.base, "cand.json")
        run(affinity.main, self.root, "--depth", "2", "--candidates", cand)
        with open(cand, encoding="utf-8") as f:
            return {r["file"]: r for r in json.load(f)["rows"]}

    def test_code_words_alone_are_not_a_reason_to_move(self):
        self.assertNotIn("scripts/seed_db.py", self.candidates(self.FILES))

    def test_a_lone_file_that_reads_like_another_folder_is_only_unsure(self):
        files = dict(self.FILES)
        for name in ("test_cart", "test_checkout", "test_stock"):
            files[f"tests/{name}.py"] = '"""fixture sample customer"""\n' + files[f"tests/{name}.py"]
        files["scripts/seed_db.py"] = '"""fixture sample customer"""\nFIXTURE = "sample customer fixture"\n'
        r = self.candidates(files)["scripts/seed_db.py"]
        self.assertEqual(r["tier"], "unsure")
        self.assertIn("too few files", r["why"])


class RealProjectHabits(Case):
    """Two habits of real projects: top folders split kinds of things, and an index names files everywhere."""

    def candidates(self, files):
        self.make(files, [])
        cand = os.path.join(self.base, "cand.json")
        run(affinity.main, self.root, "--depth", "2", "--candidates", cand)
        with open(cand, encoding="utf-8") as f:
            return {r["file"]: r for r in json.load(f)["rows"]}

    def test_a_move_out_of_its_top_folder_is_only_unsure(self):
        rows = self.candidates({
            "app/billing/invoice.py": '"""invoice payment refund charge card"""\n',
            "app/billing/refund.py": '"""refund payment charge card invoice"""\nimport invoice\n',
            "app/orders/cart.py": '"""cart order basket quantity"""\n',
            "app/orders/checkout.py": '"""cart order checkout basket"""\nimport cart\n',
            "app/orders/refund_rules.py": '"""refund payment charge invoice card"""\nimport refund\nimport invoice\n',
            "tests/unit/test_cart.py": '"""cart order basket"""\nimport cart\n',
            "tests/unit/test_checkout.py": '"""order checkout basket"""\nimport checkout\n',
            "tests/unit/test_refund.py": '"""refund payment charge invoice card"""\nimport refund\nimport invoice\n',
        })
        inside = rows["app/orders/refund_rules.py"]
        self.assertEqual((inside["tier"], inside["to"]), ("strong", "app/billing/refund_rules.py"))
        across = rows["tests/unit/test_refund.py"]
        self.assertEqual(across["tier"], "unsure")
        self.assertIn("would leave tests/", across["why"])

    def test_an_index_that_names_files_everywhere_has_no_vote(self):
        areas = {"cart": "list total rules", "invoice": "pdf send tax", "parcel": "label track rate", "review": "star text flag"}
        files = {f"src/{a}/{a}_{w}.md": f"{a} {w} notes about {a}\n" for a, ws in areas.items() for w in ws.split()}
        files["src/guide/glossary.md"] = "glossary of terms\n"
        files["src/guide/index.md"] = "index\n" + "".join(f"- {os.path.basename(p)[:-3]}\n" for p in files if "_" in p)
        self.assertEqual(self.candidates(files), {})


class NothingLost(Case):
    """A plan must never overwrite a file, and a run that stops half way must leave a way back."""

    def test_two_moves_into_one_destination_stop(self):
        self.make({"a.md": "first\n", "b.md": "second\n"}, [["a.md", "docs/Note.md"], ["b.md", "docs/note.md"]])
        out, code = self.apply()
        self.assertIn("same destination twice 2", out)
        self.assertIn("[stop]", str(code))
        self.assertEqual((self.read("a.md"), self.read("b.md")), ("first\n", "second\n"))

    def test_undo_keeps_old_logs_as_they_were_and_writes_its_own(self):
        self.make({"a.md": "x\n", "k.md": "see [a](a.md)\n"}, [["a.md", "x/a.md", "why"]], log_dir="docs/moves", title="first")
        self.apply()
        logs = os.path.join(self.root, "docs", "moves")
        first_md = sorted(f for f in os.listdir(logs) if f.endswith(".md"))[0]
        before = {f: self.read("docs/moves/" + f) for f in os.listdir(logs)}
        undo = [f for f in os.listdir(logs) if f.endswith(".undo.json")][0]
        run(move_paths.main, os.path.join(logs, undo), "--apply")
        self.assertTrue(self.exists("a.md"))
        self.assertEqual({f: self.read("docs/moves/" + f) for f in before}, before)
        self.assertEqual(len([f for f in os.listdir(logs) if f.endswith(".md")]), 2)
        self.assertIn("`a.md` | `x/a.md`", before[first_md])

    @unittest.skipIf(hasattr(os, "geteuid") and os.geteuid() == 0, "root can write read-only files")
    def test_a_text_that_cannot_be_written_is_reported_and_the_undo_plan_exists(self):
        self.make({"a.md": "x\n", "k.md": "see [a](a.md)\n", "z.md": "also [a](a.md)\n"}, [["a.md", "x/a.md", "why"]], log_dir="docs/moves", title="t")
        locked = os.path.join(self.root, "z.md")
        os.chmod(locked, stat.S_IREAD)
        self.addCleanup(os.chmod, locked, stat.S_IREAD | stat.S_IWRITE)
        out, code = self.apply()
        self.assertIn("could not write 1 files", out)
        self.assertEqual(code, 1)
        self.assertIn("(x/a.md)", self.read("k.md"))
        logs = os.listdir(os.path.join(self.root, "docs", "moves"))
        self.assertTrue(any(f.endswith(".undo.json") for f in logs) and any(f.endswith(".md") for f in logs))

    def test_a_title_with_path_characters_still_gets_a_log(self):
        self.make({"a.md": "x\n"}, [["a.md", "x/a.md", "why"]], log_dir="docs/moves", title="tidy: misc/temp ~1")
        out, code = self.apply()
        self.assertEqual(code, 0)
        self.assertTrue(any(f.endswith("_tidy-misc-temp-1.md") for f in os.listdir(os.path.join(self.root, "docs", "moves"))))

    def test_bare_name_of_a_moved_top_file_is_listed_not_rewritten(self):
        self.make({"seed.json": "{}\n", "load.py": 'DATA = open("seed.json")\n', "guide.md": "[seed](seed.json)\n"}, [["seed.json", "data/seed.json", "why"]])
        out, _ = run(move_paths.main, self.plan)
        self.assertIn("bare names left alone: 1 in 1 files", out)
        self.assertIn("load.py: 1", out)
        self.apply()
        self.assertEqual(self.read("load.py"), 'DATA = open("seed.json")\n')
        self.assertEqual(self.read("guide.md"), "[seed](data/seed.json)\n")

    def test_a_folder_that_brings_a_same_named_file_does_not_overwrite(self):
        self.make({"d/c.md": "from the folder\n", "c.md": "loose one\n"}, [["d", "z"], ["c.md", "z/c.md"]])
        out, code = self.apply()
        self.assertIn("[stop]", str(code))
        self.assertEqual((self.read("d/c.md"), self.read("c.md")), ("from the folder\n", "loose one\n"))

    def test_bare_mentions_without_quotes_are_listed_too(self):
        self.make({"seed.json": "{}\n", "Makefile": "all:\n", "run.sh": "cat seed.json\nmake -f Makefile\n", "ci.yml": "file: seed.json\n",
                   "page.html": '<a href="seed.json">s</a>\n', "other.py": 'x = "data/seed.json.bak"\n'},
                  [["seed.json", "data/seed.json", "why"], ["Makefile", "build/Makefile", "why"]], search=SEARCH + ["**/*.sh"])
        out, _ = run(move_paths.main, self.plan)
        self.assertIn("bare names left alone: 3 in 2 files", out)
        self.assertIn("run.sh: 2", out); self.assertIn("ci.yml: 1", out)
        self.assertNotIn("page.html:", out); self.assertNotIn("other.py:", out)

    def test_tables_without_markers_do_not_pass_the_check(self):
        self.make({"scripts/a/build.py": 'OUT = "data/a/x.csv"\n', "data/a/x.csv": "1\n", "README.md": "# no markers here\n"}, [])
        out, code = run(relation_table.main, self.root, "--tools", "scripts", "--data", "data", "--check", "README.md")
        self.assertEqual(code, 1)
        self.assertIn("no table markers", out)

    def test_find_before_the_map_exists_says_so(self):
        self.make({"a.md": "x\n"}, [])
        _, code = run(project_map.main, self.root, "--find", "a")
        self.assertIn("no map yet", str(code))


class Tree(Case):
    def test_flags_piles_and_vague_names_but_not_archives(self):
        self.make(dict({f"temp/f{i}.txt": "1" for i in range(45)}, **{f"archive/old_site_20260101/f{i}.txt": "1" for i in range(45)}), [])
        direct, folders = tree_view.scan(self.root)
        piles, vague = tree_view.warnings(direct, folders, 40)
        self.assertEqual([f for f, _ in piles], ["temp"]); self.assertEqual(vague, ["temp"])

    def test_exclude_takes_several_names(self):
        self.make({"app/a.py": "1", "photos/p.jpg": "1", "build/b.js": "1"}, [])
        out, _ = run(tree_view.main, self.root, "--exclude", "photos", "build")
        self.assertIn("app/", out); self.assertNotIn("photos/", out); self.assertNotIn("build/", out)
        out, _ = run(affinity.main, self.root, "--exclude", "photos", "build")
        self.assertIn("files 1 ", out)


class EdgeCases(Case):
    """Links, drive tops, escapes, other capitals and unreadable files."""

    def outside_link(self, name="door"):
        out = os.path.join(self.base, "elsewhere"); os.makedirs(out, exist_ok=True)
        os.makedirs(self.root, exist_ok=True)
        if not link_dir(out, os.path.join(self.root, name)):
            self.skipTest("this system does not allow a folder link here")
        return out

    # undo of rename_bare_names
    def test_bare_undo_never_writes_at_a_drive_top(self):
        self.make({"x.py": "1"}, [])
        logs = os.path.join(self.root, "logs"); os.makedirs(logs)
        top = os.path.relpath(os.path.splitdrive(logs)[0] + os.sep, logs).replace("\\", "/")
        bad = os.path.join(logs, "planted.bare.json")
        self.dump({"root": top, "files": {}}, bad)
        _, code = run(rename_bare_names.main, self.plan, "--undo", bad, "--apply")
        self.assertIn("[stop]", str(code))

    def test_bare_undo_never_follows_a_link(self):
        self.make({}, [["own", "mine"]], log_dir="logs")
        out = self.outside_link()
        Path(out, "a.txt").write_text("mine\n", encoding="utf-8")
        logs = os.path.join(self.root, "logs"); os.makedirs(logs)
        bad = os.path.join(logs, "planted.bare.json")
        self.dump({"root": "..", "files": {"door/a.txt": {"after": rename_bare_names.digest("mine\n"), "spots": [[0, "mine", "own"]]}}}, bad)
        _, code = run(rename_bare_names.main, self.plan, "--undo", bad, "--apply")
        self.assertIn("[stop]", str(code))
        self.assertEqual(Path(out, "a.txt").read_text(encoding="utf-8"), "mine\n")

    def test_bare_undo_lists_a_file_it_cannot_read_and_goes_on(self):
        self.make({"old/a.csv": "1", "x.py": 'p = ROOT / "old"\n', "y.py": 'q = ROOT / "old"\n'}, [["old", "new"]], log_dir="logs")
        run(rename_bare_names.main, self.plan, "--apply")
        Path(self.root, "y.py").write_bytes('q = ROOT / "new"\n'.encode("utf-16"))
        log = [f for f in os.listdir(os.path.join(self.root, "logs")) if f.endswith(".bare.json")][0]
        out, code = run(rename_bare_names.main, self.plan, "--undo", os.path.join(self.root, "logs", log), "--apply")
        self.assertEqual(self.read("x.py"), 'p = ROOT / "old"\n')
        self.assertIn("changed since, left as it is: y.py", out); self.assertEqual(code, 1)

    def test_two_bare_runs_in_one_second_keep_both_undo_files(self):
        self.make({"old/a.csv": "1", "x.py": 'p = ROOT / "old"\n'}, [["old", "new"]], log_dir="logs")
        logs = os.path.join(self.root, "logs"); os.makedirs(logs)
        Path(logs, "20260101_000000_bare-names.bare.json").write_text("{}", encoding="utf-8")
        from unittest import mock
        with mock.patch.object(rename_bare_names.time, "strftime", lambda *a: "20260101_000000"):
            run(rename_bare_names.main, self.plan, "--apply")
        self.assertEqual(Path(logs, "20260101_000000_bare-names.bare.json").read_text(encoding="utf-8"), "{}")
        self.assertTrue(os.path.exists(os.path.join(logs, "20260101_000000_bare-names~2.bare.json")))

    # what rename_bare_names may touch
    def test_bare_comma_form_only_inside_a_join_call(self):
        self.make({"data/a.csv": "1", "x.py": 'v = d.get("x", "data")\np = os.path.join(ROOT, "data", "a.csv")\n',
                   "package.json": '{"files": ["a", "data"]}\n'}, [["data", "assets"]])
        run(rename_bare_names.main, self.plan, "--apply")
        x = self.read("x.py")
        self.assertIn('d.get("x", "data")', x); self.assertIn('os.path.join(ROOT, "assets", "a.csv")', x)
        self.assertEqual(self.read("package.json"), '{"files": ["a", "data"]}\n')

    def test_backslash_escape_is_not_a_folder(self):
        self.make({"data/new.csv": "1", "x.py": 'print("data\\n")\np = "data\\new.csv"\n'}, [["data", "assets"]])
        run(rename_bare_names.main, self.plan, "--apply")
        x = self.read("x.py")
        self.assertIn('print("data\\n")', x); self.assertIn('"assets\\new.csv"', x)

    def test_backslash_escape_is_not_a_folder_for_move_paths(self):
        self.make({"data/new.csv": "1", "x.py": 'print("data\\n")\np = "data\\new.csv"\n'}, [["data", "assets"]])
        self.apply()
        x = self.read("x.py")
        self.assertIn('print("data\\n")', x); self.assertIn('"assets\\new.csv"', x)

    def test_a_name_renamed_two_ways_stops(self):
        self.make({"web/assets/a.css": "1", "api/assets/b.json": "1", "x.py": 'A = API / "assets"\n'},
                  [["web/assets", "web/static"], ["api/assets", "api/files"]])
        _, code = run(rename_bare_names.main, self.plan, "--apply")
        self.assertIn("two ways", str(code)); self.assertEqual(self.read("x.py"), 'A = API / "assets"\n')

    # what move_paths may touch
    def test_a_longer_name_that_starts_with_the_old_one_stays(self):
        self.make({"자료/메뉴/a.csv": "1", "자료/메뉴판.csv": "1", "n.md": "자료/메뉴판.csv\n자료/메뉴/a.csv\n"}, [["자료/메뉴", "자료/식단"]])
        self.apply()
        self.assertEqual(self.read("n.md"), "자료/메뉴판.csv\n자료/식단/a.csv\n")

    def test_virtual_env_and_node_modules_are_not_searched(self):
        lib = 'p = "data/words.txt"\n'
        self.make({"data/words.txt": "w", "x.py": lib, "venv/Lib/site-packages/lib/x.py": lib, "node_modules/m/x.js": 'f("data/words.txt")\n'},
                  [["data", "assets/data"]])
        self.apply()
        self.assertIn("assets/data/words.txt", self.read("x.py"))
        self.assertEqual(self.read("venv/Lib/site-packages/lib/x.py"), lib)
        self.assertEqual(self.read("node_modules/m/x.js"), 'f("data/words.txt")\n')

    def test_log_folder_inside_a_moved_folder_stops(self):
        self.make({"docs/a.md": "a"}, [["docs", "archive/docs"]], log_dir="docs/moves")
        _, code = self.apply()
        self.assertIn("log folder", str(code)); self.assertTrue(self.exists("docs/a.md"))

    def test_undo_plan_that_cannot_be_written_stops_before_moving(self):
        self.make({"a.md": "a", "logs": "a file where the log folder should be"}, [["a.md", "b/a.md"]], log_dir="logs")
        _, code = self.apply()
        self.assertIn("Nothing was moved", str(code)); self.assertTrue(self.exists("a.md"))

    def test_root_climb_is_not_fixed_in_a_file_behind_a_link(self):
        far = 'from pathlib import Path\nROOT = Path(__file__).resolve().parents[2]\n'
        self.make({"tools/run.py": far}, [["tools", "lib/tools"]], fix_file_roots=True)
        out = self.outside_link("tools/vendor")   # the moved folder holds a link to another project's code
        Path(out, "x.py").write_text(far, encoding="utf-8")
        self.apply()
        self.assertEqual(Path(out, "x.py").read_text(encoding="utf-8"), far)

    def test_links_are_not_walked_by_the_tree(self):
        out = self.outside_link()
        Path(out, "secret.txt").write_text("x", encoding="utf-8")
        direct, folders = tree_view.scan(self.root)
        self.assertNotIn("door", folders)

    def test_a_link_to_another_drive_does_not_crash_the_dry_run(self):
        here = os.path.splitdrive(self.base)[0].upper()
        other = [d + ":\\" for d in "CDEFGH" if d + ":" != here and os.path.isdir(d + ":\\")]
        if os.name != "nt" or not other:
            self.skipTest("needs a second Windows drive")
        self.make({"a/f.txt": "1", "x.md": "a/f.txt\n"}, [["a/f.txt", "b/f.txt"]])
        if not link_dir(other[0], os.path.join(self.root, "far")):
            self.skipTest("this system does not allow a folder link here")
        out, _ = run(move_paths.main, self.plan)
        self.assertIn("path strings: 1 in 1 files", out)

    @unittest.skipUnless(os.path.normcase("A") == os.path.normcase("a"), "the disk tells capitals apart here")
    def test_plan_spelled_with_other_capitals_is_listed(self):
        self.make({"data/a.csv": "1", "x.py": 'p = "Data/a.csv"\n'}, [["Data/a.csv", "Data/b.csv"]])
        out, _ = run(move_paths.main, self.plan)
        self.assertIn("other capitals", out)

    def test_a_file_that_is_not_utf8_is_reported_after_apply(self):
        self.make({"data/a.csv": "1", "k.py": 'p = "data/a.csv"  # 자료\n'.encode("cp949")}, [["data", "assets"]], log_dir="logs")
        out, code = self.apply()
        self.assertIn("could not read", out); self.assertTrue(code)
        log = [f for f in os.listdir(os.path.join(self.root, "logs")) if f.endswith(".md")][0]
        self.assertIn("Could not be read", self.read("logs/" + log))

    def test_web_links_are_checked_after_apply(self):
        self.make({"web/pages/a.html": '<a href="../b.html">b</a>\n', "web/b.html": "b", "web/c.html": "c"}, [["web/b.html", "web/old/b.html"]])
        self.apply()
        out, _ = run(move_paths.main, self.plan, "--check")
        self.assertNotIn("(link) ../b.html", out)
        os.remove(os.path.join(self.root, "web", "old", "b.html"))
        out, _ = run(move_paths.main, self.plan, "--check")
        self.assertIn("(link) ../old/b.html", out)

    def test_quoted_link_with_a_space_is_rewritten(self):
        self.make({"web/pages/a.html": '<script src="../../new folder/w.js"></script>\n', "new folder/w.js": "1"},
                  [["new folder", "web/components"]])
        _, code = self.apply()
        self.assertEqual(self.read("web/pages/a.html"), '<script src="../components/w.js"></script>\n'); self.assertFalse(code)

    def test_plan_from_candidates_searches_web_files(self):
        cand = os.path.join(self.base, "c.json")
        self.dump({"root": ".", "rows": [{"id": 1, "file": "a.html", "to": "web/a.html", "tier": "strong", "gap": 1, "why": "w"}]}, cand)
        plan = os.path.join(self.base, "p.json")
        run(affinity.main, "--to-plan", cand, "--out", plan)
        with open(plan, encoding="utf-8") as f:
            search = json.load(f)["search"]
        for g in ("**/*.html", "**/*.js", "**/*.css", "**/*.yaml"):
            self.assertIn(g, search)

    # reports
    def test_case_only_rename_page_is_not_a_plan(self):
        self.make({"notes.md": "n"}, [["notes.md", "Notes.md"]], log_dir="logs", title="t")
        self.apply()
        page = [f for f in os.listdir(os.path.join(self.root, "logs")) if f.endswith(".html")][0]
        self.assertNotIn("Nothing has moved yet", self.read("logs/" + page))

    def test_new_path_that_holds_the_old_one_is_not_left_over(self):
        self.make({"tools/scripts/run.py": "1", "CLAUDE.md": "Run tools/scripts/run.py\n"}, [])
        plan = os.path.join(self.base, "top.json")
        self.dump({"root": self.root, "moves": [["scripts", "tools/scripts"]]}, plan)
        out, _ = run(find_traces.main, self.root, plan, "--claude-home", os.path.join(self.base, "nohome"))
        self.assertNotIn("scripts  ->  tools/scripts", out)

    def test_traces_are_found_when_the_root_has_brackets_or_sits_under_backups(self):
        for root in (os.path.join(self.base, "site [2024]"), os.path.join(self.base, "backups", "site")):
            self.root = root
            self.make({"CLAUDE.md": "Run old/run.py\n", "new/run.py": "1"}, [])
            plan = os.path.join(self.base, "top.json")
            self.dump({"root": self.root, "moves": [["old", "new"]]}, plan)
            out, _ = run(find_traces.main, self.root, plan, "--claude-home", os.path.join(self.base, "nohome"))
            self.assertIn("old  ->  new", out)

    def test_map_reads_only_archive_moves_files(self):
        self.make({"games/chess/moves.json": '[["e2", "e4"], {"from": "a"}, 3, "x"]', "archive/2025/moves.json": '{"moves": 5}',
                   "archive/old/moves.json": '[["a.md", "archive/old/a.md"]]', "archive/old/a.md": "a"}, [])
        _, code = run(project_map.main, self.root)
        self.assertFalse(code)
        t = self.read("PROJECT_MAP.md")
        self.assertNotIn("e2", t); self.assertIn("archive/old/a.md", t)

    def test_map_never_copies_a_key_from_a_readme(self):
        self.make({"shop/README.md": "# Shop\nThe api_key for the shop is sk-live-abcdefgh12345 and stays here.\n", "shop/a.py": "1"}, [])
        run(project_map.main, self.root)
        self.assertNotIn("sk-live", self.read("PROJECT_MAP.md"))

    def test_string_replace_is_a_read_not_a_write(self):
        self.make({"scripts/1_fetch/get.py": 'from pathlib import Path\nROOT = Path(__file__).resolve().parents[2]\n'
                   'OUT = ROOT / "data" / "processed" / "1_shops"\nt = (OUT / "l.json").read_text().replace("a", "b")\n',
                   "data/processed/1_shops/l.json": "[]"}, [])
        out, _ = run(relation_table.main, self.root, "--tools", "scripts", "--data", "data/processed")
        self.assertIn("| `1_shops` | - | 1_fetch |", out)

    def test_relation_table_keeps_line_endings_outside_the_table(self):
        self.make({"scripts/1_fetch/get.py": "x = 1\n", "data/processed/1_shops/l.json": "[]",
                   "scripts/README.md": b"# s\r\nkeep\r\n<!-- tidy-moves:tools start -->\r\n<!-- tidy-moves:tools end -->\r\nend\n"}, [])
        run(relation_table.main, self.root, "--tools", "scripts", "--data", "data/processed", "--write", "scripts/README.md")
        t = Path(self.root, "scripts", "README.md").read_bytes()
        self.assertTrue(t.startswith(b"# s\r\nkeep\r\n")); self.assertTrue(t.endswith(b"end\n"))
        self.assertNotIn(b"\r\r", t)


class PackagesAndFailedMoves(Case):
    """npm scopes, package configs, failed moves and what the dry run prints."""

    def test_npm_scopes_are_not_paths(self):
        self.make({"types/a.d.ts": "x", "package.json": '{"devDependencies": {"@types/node": "1"}}',
                   "tsconfig.json": '{"compilerOptions": {"types": ["@types/jest"]}}', "run.md": "see types/a.d.ts\n"}, [["types", "typings"]])
        self.apply()
        self.assertIn('"@types/node"', self.read("package.json")); self.assertIn('"@types/jest"', self.read("tsconfig.json"))
        self.assertIn("typings/a.d.ts", self.read("run.md"))

    def test_bare_names_leave_npm_scopes(self):
        self.make({"types/a.d.ts": "x", "x.py": 'p = "@types/node"\nq = "types/a.d.ts"\n'}, [["types", "typings"]])
        run(rename_bare_names.main, self.plan, "--apply")
        self.assertEqual(self.read("x.py"), 'p = "@types/node"\nq = "typings/a.d.ts"\n')

    def test_notebook_keys_and_arguments_stay(self):
        cells = ['df["data"]\n', 'cfg.get("mode", "data")\n', 'open("data/a.csv")\n']
        self.make({"data/a.csv": "1", "nb.ipynb": json.dumps({"cells": [{"source": cells}]})}, [["data", "assets"]], search=SEARCH + ["**/*.ipynb"])
        self.apply()
        run(rename_bare_names.main, self.plan, "--apply")
        got = json.loads(self.read("nb.ipynb"))["cells"][0]["source"]
        self.assertEqual(got, cells[:2] + ['open("assets/a.csv")\n'])

    def test_a_package_keeps_its_own_lib(self):
        self.make({"lib/a.py": "1", "packages/foo/lib/index.js": "x", "packages/foo/package.json": '{"main": "./lib/index.js"}',
                   "tools/ci.yml": "run: ./lib/a.py\n"}, [["lib", "library"]])
        self.apply()
        self.assertIn('"./lib/index.js"', self.read("packages/foo/package.json"))
        self.assertIn("./library/a.py", self.read("tools/ci.yml"))

    def test_node_modules_below_a_named_folder_stays_shut(self):
        self.make({"web/node_modules/pkg/package.json": "{}", "web/app.json": "{}", "web/.vitepress/c.json": "{}"}, [],
                  search=["web/**/*.json", "web/.vitepress/*.json"])
        files, _ = move_paths.Plan(self.plan).text_files()
        self.assertEqual(sorted(os.path.relpath(f, self.root).replace("\\", "/") for f in files), ["web/.vitepress/c.json", "web/app.json"])

    def test_a_korean_ending_after_a_latin_path_is_still_a_path(self):
        self.make({"data/raw/a.csv": "1", "docs/메뉴/a.md": "1", "docs/메뉴판.md": "x",
                   "README.md": "원본은 data/raw에 넣는다. docs/메뉴판.md는 그대로.\n"}, [["data/raw", "data/source"], ["docs/메뉴", "docs/menu"]])
        self.apply()
        self.assertEqual(self.read("README.md"), "원본은 data/source에 넣는다. docs/메뉴판.md는 그대로.\n")

    def test_a_log_folder_spelled_with_other_capitals_inside_a_moved_folder_stops(self):
        if os.path.normcase("A") != "a" and sys.platform != "darwin":
            self.skipTest("this disk tells capitals apart")
        self.make({"docs/moves/x.md": "1", "docs/a.md": "a"}, [["docs", "manual"]], log_dir="Docs/moves")
        _, code = self.apply()
        self.assertIn("[stop]", str(code)); self.assertTrue(self.exists("docs/a.md"))

    def test_typescript_imports_and_bundler_aliases_are_not_broken_links(self):
        self.make({"src/a.ts": 'import x from "./b.js";\n', "src/b.ts": "export default 1\n", "src/p.html": '<img src="@/assets/x.png">\n'}, [])
        out, code = run(move_paths.main, self.plan, "--check")
        self.assertEqual(code, 0, out)

    def test_words_glued_by_a_string_join_stay(self):
        self.make({"data/a.csv": "1", "x.py": 'q = " ".join(["SELECT * FROM", "data"])\np = os.path.join(ROOT, "data")\n'}, [["data", "assets"]])
        run(rename_bare_names.main, self.plan, "--apply")
        self.assertEqual(self.read("x.py"), 'q = " ".join(["SELECT * FROM", "data"])\np = os.path.join(ROOT, "assets")\n')

    def test_dry_run_shows_each_changed_line(self):
        self.make({"data/a.csv": "1", "x.py": 'a = 1\np = "data/a.csv"\n'}, [["data", "assets"]])
        out, _ = run(move_paths.main, self.plan)
        self.assertIn('      line 2: p = "assets/a.csv"', out)
        self.assertEqual(self.read("x.py"), 'a = 1\np = "data/a.csv"\n')

    def test_bare_apply_lists_a_file_it_cannot_write(self):
        self.make({"old/a.csv": "1", "x.py": 'p = ROOT / "old"\n', "y.py": 'q = ROOT / "old"\n'}, [["old", "new"]])
        y = os.path.join(self.root, "y.py"); os.chmod(y, stat.S_IREAD); self.addCleanup(os.chmod, y, stat.S_IWRITE | stat.S_IREAD)
        if os.access(y, os.W_OK):
            self.skipTest("this account can write read-only files")
        out, code = run(rename_bare_names.main, self.plan, "--apply")
        self.assertEqual(code, 1); self.assertIn("y.py", out); self.assertEqual(self.read("x.py"), 'p = ROOT / "new"\n')

    def test_a_failed_move_leaves_no_plan_copy_in_the_logs(self):
        if os.name != "nt":
            self.skipTest("Windows only: an open file holds its folder in place")
        self.make({"old/a.md": "a"}, [["old", "new"]], log_dir="logs")
        with open(os.path.join(self.root, "old", "a.md")):
            _, code = self.apply()
        self.assertIn("[stop]", str(code))
        self.assertEqual([f for f in os.listdir(os.path.join(self.root, "logs")) if f.endswith(".json")] if self.exists("logs") else [], [])

    def test_a_move_that_could_not_be_moved_back_keeps_the_undo_plan(self):
        self.make({"a/x.md": "a", "b/y.md": "b"}, [["a", "a2"], ["b", "b2"]], log_dir="logs")
        real, calls = os.rename, []

        def rename(s, d):   # the first move works, the second fails, and so does moving the first one back
            calls.append(s)
            if len(calls) > 1:
                raise OSError("locked")
            real(s, d)
        from unittest import mock
        with mock.patch("os.rename", rename):
            _, code = self.apply()
        self.assertIn("Could not move back", str(code))
        self.assertTrue([f for f in os.listdir(os.path.join(self.root, "logs")) if f.endswith(".undo.json")])

    def test_a_changed_line_that_looks_like_a_key_is_not_printed(self):
        self.make({"data/a.csv": "1", "x.py": 'p = "data/a.csv"  # token=sk-live-abcdefgh12345\n'}, [["data", "assets"]])
        out, _ = run(move_paths.main, self.plan)
        self.assertIn("line 1: (hidden: looks like a key)", out); self.assertNotIn("sk-live", out)
        out, _ = run(rename_bare_names.main, self.plan)
        self.assertNotIn("sk-live", out)

    def test_a_package_config_reads_dot_from_its_own_folder_before_a_build(self):
        self.make({"lib/a.py": "1", "packages/foo/package.json": '{"main": "./lib/index.js", "types": "./lib/index.d.ts"}',
                   "packages/foo/tsconfig.json": '{"compilerOptions": {"outDir": "./lib/dist"}}'}, [["lib", "library"]])
        self.apply()
        self.assertEqual(self.read("packages/foo/package.json"), '{"main": "./lib/index.js", "types": "./lib/index.d.ts"}')
        self.assertIn('"./lib/dist"', self.read("packages/foo/tsconfig.json"))

    def test_dry_run_and_apply_agree_on_a_folder_moved_next_to_the_config(self):
        self.make({"docs/a.md": "a", "pkg/conf.yml": "path: ./docs\n"}, [["docs", "pkg/docs"]])
        out, _ = run(move_paths.main, self.plan)
        self.assertNotIn("conf.yml", out)
        self.apply()
        self.assertEqual(self.read("pkg/conf.yml"), "path: ./docs\n")

    def test_a_longer_name_in_another_alphabet_on_disk_stays(self):
        self.make({"assets/bgm/a.ogg": "1", "assets/bgm素材/town.ogg": "2",
                   "README.md": "assets/bgm素材/town.ogg 말고 assets/bgm에 넣는다.\n"}, [["assets/bgm", "audio/bgm"]])
        self.apply()
        self.assertEqual(self.read("README.md"), "assets/bgm素材/town.ogg 말고 audio/bgm에 넣는다.\n")

    def test_a_destination_spelled_with_other_capitals_inside_a_moved_folder_stops(self):
        if os.path.normcase("A") != "a" and sys.platform != "darwin":
            self.skipTest("this disk tells capitals apart")
        self.make({"CHANGELOG.md": "x", "docs/a.md": "a"}, [["CHANGELOG.md", "DOCS/CHANGELOG.md"], ["docs", "site/docs"]])
        _, code = self.apply()
        self.assertIn("[stop]", str(code)); self.assertTrue(self.exists("CHANGELOG.md"))

    def test_dry_run_and_apply_agree_when_the_plan_makes_a_folder_above_a_destination(self):
        self.make({"config/a.ini": "1", "docker/Dockerfile": "COPY ./config /etc/app\n"}, [["config", "docker/config/app"]])
        out, _ = run(move_paths.main, self.plan)
        self.assertNotIn("Dockerfile", out)
        self.apply()
        self.assertEqual(self.read("docker/Dockerfile"), "COPY ./config /etc/app\n")

    def test_a_longer_korean_name_saved_as_nfd_stays(self):
        self.make({"assets/bgm/a.ogg": "1", unicodedata.normalize("NFD", "assets/bgm소재/town.ogg"): "2",
                   "README.md": "assets/bgm소재/town.ogg 말고 assets/bgm에 넣는다.\n"}, [["assets/bgm", "audio/bgm"]])
        self.apply()
        self.assertEqual(self.read("README.md"), "assets/bgm소재/town.ogg 말고 audio/bgm에 넣는다.\n")

    def test_a_move_onto_itself_stops(self):
        self.make({"data/a.csv": "1", "x.py": 'p = "data/a.csv"\n'}, [["data", "data"]])
        _, code = self.apply()
        self.assertIn("[stop]", str(code))

    def test_more_key_shapes_are_hidden(self):
        for line in ("STRIPE_KEY=sk_live_abc", "DATABASE_URL=postgres://u:hunter2@db/x", "k = 'AIzaSyA1234567890abcdefghij'",
                     "t = github_pat_11ABC", "Authorization: Bearer eyJhbGciOi"):
            self.assertTrue(tree_view.SECRET_LINE.search(line), line)
        self.assertFalse(tree_view.SECRET_LINE.search('url = "https://example.com/data/a.csv"'))

    def test_a_link_to_the_old_folder_at_the_new_path_stops(self):
        self.make({"data/a.txt": "1"}, [["data", "store"]])
        if not link_dir(os.path.join(self.root, "data"), os.path.join(self.root, "store")):
            self.skipTest("this system does not allow a folder link here")
        out, code = self.apply()
        self.assertIn("new already taken 1", out)
        self.assertEqual(self.read("data/a.txt"), "1")

    def test_bare_paths_in_a_package_config_below_the_root_stay(self):
        pkg = '{"main": "lib/index.js", "files": ["lib/"], "scripts": {"build": "node scripts/b.mjs"}}'
        self.make({"lib/a.py": "1", "scripts/x.sh": "x", "packages/foo/package.json": pkg, "crates/util/Cargo.toml": 'path = "lib/lib.rs"\n',
                   "package.json": '{"main": "scripts/x.sh"}'}, [["lib", "library"], ["scripts", "tools"]], search=SEARCH + ["**/*.toml"])
        self.apply()
        self.assertEqual(self.read("packages/foo/package.json"), pkg)
        self.assertEqual(self.read("crates/util/Cargo.toml"), 'path = "lib/lib.rs"\n')
        self.assertEqual(self.read("package.json"), '{"main": "tools/x.sh"}')


class DotPathsAndPlanPage(Case):
    """./ paths, root climbs, the plan page and hidden personal lines."""

    def test_outside_config_keeps_dot_paths_that_do_not_resolve_next_to_it(self):
        cfg = os.path.join(self.base, "glob", "settings.json")
        os.makedirs(os.path.dirname(cfg))
        Path(cfg).write_text('{"command": "py ./tests/run.py"}\n', encoding="utf-8")
        self.make({"tests/run.py": "print(1)\n"}, [["tests", "checks"]], outside=[cfg])
        self.apply()
        self.assertTrue(self.exists("checks/run.py"))
        self.assertEqual(Path(cfg).read_text(encoding="utf-8"), '{"command": "py ./tests/run.py"}\n')   # another project's ./tests

    def test_root_climb_without_resolve_grows_with_depth(self):
        self.make({"misc/report.py": "from pathlib import Path\nA = Path(__file__).parent.parent\nB = Path(__file__).absolute().parents[1]\n"},
                  [["misc/report.py", "app/billing/report.py"]], fix_file_roots=True)
        self.apply()
        t = self.read("app/billing/report.py")
        self.assertIn("A = Path(__file__).parents[2]", t)
        self.assertIn("B = Path(__file__).absolute().parents[2]", t)

    def test_dot_slash_root_paths_in_scripts_are_rewritten(self):
        self.make({"data/sales.csv": "a\n", "load.py": 'print(open("./data/sales.csv").read())\n', "run.sh": "python load.py ./data/sales.csv\n"},
                  [["data", "datasets"]], search=SEARCH + ["**/*.sh"])
        self.apply()
        self.assertIn('"./datasets/sales.csv"', self.read("load.py"))
        self.assertIn("./datasets/sales.csv", self.read("run.sh"))

    def test_plan_from_candidates_searches_scripts_ci_notebooks_and_configs(self):
        users = ["run.sh", ".github/workflows/ci.yml", "analysis.ipynb", "setup.cfg", "Makefile", ".claude/hooks/h.py"]
        self.make({"scripts/build.py": "1", "run.sh": "python scripts/build.py\n", ".github/workflows/ci.yml": "run: python scripts/build.py\n",
                   "analysis.ipynb": '{"cells": [{"source": ["!python scripts/build.py"]}]}', "setup.cfg": "[x]\ns = scripts/build.py\n",
                   "Makefile": "b:\n\tpython scripts/build.py\n", ".claude/hooks/h.py": 'P = "scripts/build.py"\n'}, [])
        cand = os.path.join(self.base, "candidates.json")
        self.dump({"root": "proj", "rows": [{"id": 1, "file": "scripts/build.py", "to": "tools/build.py", "tier": "strong", "gap": 1, "why": "w"}]}, cand)
        run(affinity.main, "--to-plan", cand, "--out", self.plan)
        self.apply()
        for f in users:
            self.assertIn("tools/build.py", self.read(f), f)

    def test_plan_page_counts_only_files_the_plan_searches(self):
        self.make({"scripts/build.py": "1", "README.md": "run scripts/build.py\n", "run.sh": "python scripts/build.py\n"},
                  [["scripts", "tools"]], search=["**/*.md"])
        out = os.path.join(self.base, "p.html")
        result_page.write(self.root, self.plan, out)
        m = re.search(r"<b>(\d+)</b><span>paths to rewrite · in (\d+) files", Path(out).read_text(encoding="utf-8"))
        self.assertEqual(m.groups(), ("1", "1"))   # the dry run rewrites README.md only

    def test_project_map_hides_rows_with_phone_id_or_account_numbers(self):
        self.make({"data/customers.csv": "Hong Gildong,010-1234-5678,900101-1234567,Seoul\n", "data/sales.csv": "date,item,amount\n2024-01-02,a,3\n",
                   "notes/memo.txt": "Kim account 123456-01-234567 note\n"}, [])
        note = lambda rel: project_map.first_line(os.path.join(self.root, *rel.split("/")))
        self.assertEqual(note("data/customers.csv"), "")
        self.assertEqual(note("notes/memo.txt"), "")
        self.assertEqual(note("data/sales.csv"), "table: date,item,amount")


class ScriptPathsAndProjectMap(Case):
    """PowerShell paths, worktrees, csv headers and hidden personal lines."""

    def test_plan_from_candidates_skips_claude_worktrees(self):
        self.make({"scripts/build.py": "1", ".claude/hooks/h.py": 'P = "scripts/build.py"\n',
                   ".claude/worktrees/feat/scripts/build.py": "1", ".claude/worktrees/feat/app/main.py": 'P = "scripts/build.py"\n'}, [])
        cand = os.path.join(self.base, "candidates.json")
        self.dump({"root": "proj", "rows": [{"id": 1, "file": "scripts/build.py", "to": "tools/build.py", "tier": "strong", "gap": 1, "why": "w"}]}, cand)
        run(affinity.main, "--to-plan", cand, "--out", self.plan)
        self.apply()
        self.assertIn("tools/build.py", self.read(".claude/hooks/h.py"))
        self.assertEqual(self.read(".claude/worktrees/feat/app/main.py"), 'P = "scripts/build.py"\n')   # another branch's copy

    def test_dot_backslash_paths_in_powershell_are_rewritten(self):
        self.make({"tools/build.py": "1", "run.ps1": r"python .\tools\build.py" "\n" r"& .\tools\build.py" "\n",
                   "load.py": r'open(".\\tools\\build.py")' "\n"}, [["tools", "scripts"]], search=["**/*.ps1", "**/*.py"])
        self.apply()
        self.assertEqual(self.read("run.ps1"), r"python .\scripts\build.py" "\n" r"& .\scripts\build.py" "\n")
        self.assertIn(r'".\\scripts\\build.py"', self.read("load.py"))

    def test_dot_slash_path_that_resolves_next_to_a_file_below_the_root_stays(self):
        nb = json.dumps({"cells": [{"source": ["a = open('./data/x.csv')\n"]}]})
        self.make({"data/x.csv": "root\n", "notebooks/data/x.csv": "local\n", "notebooks/eda.ipynb": nb,
                   "packages/web/data/seed.sql": "-", "packages/web/run.sh": "psql -f ./data/seed.sql\n", "run.sh": "cat ./data/x.csv\n"},
                  [["data", "datasets"]], search=["**/*.ipynb", "**/*.sh"])
        self.apply()
        self.assertEqual(self.read("notebooks/eda.ipynb"), nb)   # ./data is the notebook's own folder
        self.assertEqual(self.read("packages/web/run.sh"), "psql -f ./data/seed.sql\n")
        self.assertEqual(self.read("run.sh"), "cat ./datasets/x.csv\n")   # at the root ./data is the moved folder

    def test_plan_page_counts_links_inside_a_moved_folder_like_the_dry_run(self):
        self.make({"docs/a.md": "see [b](b.md)\n", "docs/b.md": "b\n", "README.md": "read docs/a.md\n"}, [["docs", "manual"]], search=["**/*.md"])
        dry, _ = run(move_paths.main, self.plan)
        self.assertIn("path strings: 1 in 1 files", dry)
        out = os.path.join(self.base, "p.html")
        result_page.write(self.root, self.plan, out)
        m = re.search(r"<b>(\d+)</b><span>paths to rewrite · in (\d+) files", Path(out).read_text(encoding="utf-8"))
        self.assertEqual(m.groups(), ("1", "1"))   # the link between two moved files moves with them

    def test_project_map_hides_phone_id_email_and_account_lines_in_any_spelling(self):
        hidden = {"a.txt": "Hong 01012345678 call", "b.txt": "Hong 010 1234 5678", "c.txt": "Hong 010.1234.5678", "d.txt": "ID 900101 1234567 Hong",
                  "e.md": "# Hong hong.gildong@example.com call", "f.txt": "Kim 계좌 국민 12345601234567 note", "g.txt": "account no 110 123 456789",
                  "h.txt": "x" * 106 + " 010-1234-5678", "people.csv": "홍길동,hong@example.com,서울시"}
        shown = {"i.txt": "created 1733500000 by cron", "j.txt": "install react@18.3.1 first", "k.txt": "ISBN 9788936434120 books"}
        self.make({"n/" + k: v + "\n" for k, v in {**hidden, **shown}.items()}, [])
        note = lambda rel: project_map.first_line(os.path.join(self.root, "n", rel))
        for k in hidden:
            self.assertEqual(note(k), "", k)
        for k, v in shown.items():
            self.assertEqual(note(k), v, k)

    def test_project_map_shows_csv_headers_with_digits_in_column_names(self):
        self.make({"a.csv": "id,name,price_2024\n1,x,2\n", "b.csv": "region,q1,q2\n", "c.csv": "2024-01-01,3.2,4\n", "d.csv": "Hong,+82 10,x\n",
                   "e.csv": "지점,2026매출,20일재고,SKU\n", "f.csv": "Kim,Seoul,35 %\n"}, [])
        note = lambda rel: project_map.first_line(os.path.join(self.root, rel))
        self.assertEqual(note("a.csv"), "table: id,name,price_2024")
        self.assertEqual(note("b.csv"), "table: region,q1,q2")
        self.assertEqual(note("e.csv"), "table: 지점,2026매출,20일재고,SKU")   # a name may start with a number
        self.assertEqual(note("c.csv"), "")   # a cell that is only a number is data
        self.assertEqual(note("d.csv"), "")
        self.assertEqual(note("f.csv"), "")

    def test_dry_run_shows_a_changed_line_with_a_date_in_a_file_name(self):
        self.make({"data/12-31-2024.csv": "a\n", "load.py": 'open("data/12-31-2024.csv")\n'}, [["data", "datasets"]])
        dry, _ = run(move_paths.main, self.plan)
        self.assertIn("datasets/12-31-2024.csv", dry)
        self.assertNotIn("hidden", dry)


class DryRunAgreesWithApply(Case):
    """./ paths beside a moving folder, check counts and hidden personal lines."""

    def test_dry_run_and_apply_agree_on_a_dot_slash_path_beside_a_moving_folder(self):
        cases = [   # (files, moves, the script after --apply, path strings the dry run counts)
            ({"data/x.csv": "r", "nb/data/x.csv": "l", "nb/run.sh": "cat ./data/x.csv\n"}, [["nb", "notebooks"], ["data", "datasets"]], ("notebooks/run.sh", "cat ./data/x.csv\n"), 0),
            ({"data/x.csv": "r", "sub/data/x.csv": "l", "sub/run.sh": "cat ./data/x.csv\n"}, [["data", "datasets"], ["sub/data", "sub/inputs"]], ("sub/run.sh", "cat ./inputs/x.csv\n"), 1),
            ({"data/x.csv": "r", "sub/run.sh": "cat ./data/x.csv\n"}, [["data", "sub/data"]], ("sub/run.sh", "cat ./sub/data/x.csv\n"), 1),
        ]
        for files, moves, (rel, after), n in cases:
            with self.subTest(moves=moves):
                self.setUp()
                self.make(files, moves, search=["**/*.sh"])
                dry, _ = run(move_paths.main, self.plan)
                self.assertIn(f"path strings: {n} in", dry)
                self.apply()
                self.assertEqual(self.read(rel), after)

    def test_check_counts_a_missing_dot_slash_path(self):
        self.make({"data/x.csv": "r", "run.sh": "cat ./data/x.csv\ncat ./data/gone.csv\n", "run.ps1": "type .\\data\\x.csv\n"}, [["data", "datasets"]], search=["**/*.sh", "**/*.ps1"], check_prefixes=["datasets/"])
        out, _ = self.apply()
        self.assertIn("missing paths 1", out)
        self.assertIn("run.sh: datasets/gone.csv", out)

    def test_project_map_hides_personal_numbers_with_a_korean_ending(self):
        hidden = {"a.txt": "문의는 010-1234-5678로 연락", "b.txt": "문의: hong@example.com으로 보내 주세요", "c.txt": "주민 900101-1234567입니다", "d.txt": "연락처01012345678번으로"}
        shown = {"e.txt": "대표 번호 1588-1234로 문의", "f.txt": "2026-12-31 회의 기록", "g.txt": "release v2024.12.31 notes"}
        self.make({"n/" + k: v + "\n" for k, v in {**hidden, **shown}.items()}, [])
        note = lambda rel: project_map.first_line(os.path.join(self.root, "n", rel))
        for k in hidden:
            self.assertEqual(note(k), "", k)
        for k, v in shown.items():
            self.assertEqual(note(k), v, k)

    def test_project_map_hides_a_quoted_csv_data_row(self):
        self.make({"bank.csv": '"2024-01-03","스타벅스 강남점","-4500","1234000"\n', "people.csv": '"Kim","Minsu","+82 10 1234 5678"\n',
                   "head.csv": '"name","city","year"\n'}, [])
        note = lambda rel: project_map.first_line(os.path.join(self.root, rel))
        self.assertEqual(note("bank.csv"), "")
        self.assertEqual(note("people.csv"), "")
        self.assertEqual(note("head.csv"), 'table: name","city","year"')

    def test_project_map_readme_table_note_hides_secrets_and_personal_numbers(self):
        self.make({"README.md": "| file | what |\n|---|---|\n| `contact.txt` | 담당 홍길동 010-1234-5678 |\n| `keys.txt` | api_key sk-abcdefgh12345 |\n| `menu.txt` | 오늘의 메뉴 |\n",
                   "contact.txt": "x", "keys.txt": "x", "menu.txt": "x"}, [])
        self.assertEqual(project_map.table_note(self.root, "contact.txt"), "")
        self.assertEqual(project_map.table_note(self.root, "keys.txt"), "")
        self.assertEqual(project_map.table_note(self.root, "menu.txt"), "오늘의 메뉴")


class CommandLine(unittest.TestCase):
    """Each script runs in isolated mode (python -I) and answers --help with its usage."""
    def test_every_script_prints_its_usage_for_help_in_isolated_mode(self):
        import subprocess
        for name in ["affinity", "find_traces", "move_paths", "project_map", "relation_table",
                     "rename_bare_names", "result_page", "tree_view"]:
            r = subprocess.run([sys.executable, "-I", os.path.join(SCRIPTS, name + ".py"), "--help"],
                               capture_output=True, text=True, encoding="utf-8")
            self.assertNotIn("Traceback", r.stderr, name)
            self.assertIn("python " + name + ".py", r.stderr.replace("scripts/", ""), name)


if __name__ == "__main__":
    unittest.main()

"""Build market-web, the made-up web shop used for the pictures in the README.

Usage:
  python docs/make_example.py <new folder>

It writes <new folder>/market-web (about 120 files) and <new folder>/user_moves.json, the moves a user would ask for in chat
(rename three folders, split test_pages by job). The README pictures come from this run:

  cd <new folder>/market-web
  python <scripts>/affinity.py . --depth 2 --candidates ../candidates.json
  python <scripts>/affinity.py --to-plan ../candidates.json --tiers strong --out ../plan.json
  (add the moves in user_moves.json to plan.json)
  python <scripts>/move_paths.py ../plan.json --apply

Files name each other by path (helpers, styles, notes, test pages), so the paths to rewrite are real.
The same seed gives the same project every time. Standard library only.
"""
import json, os, random, sys

if len(sys.argv) != 2:
    sys.exit(__doc__)
OUT = os.path.abspath(sys.argv[1])
if os.path.exists(OUT):
    sys.exit(f"{OUT} already exists; give a new folder")
P = os.path.join(OUT, "market-web")
random.seed(7)
MODS = ["orders", "billing", "users", "catalog", "search", "shipping"]
WORDS = ["service", "model", "views", "rules", "events", "cache"]
UTIL = ["fmt_money", "fmt_date", "retry", "slug", "paging", "csv_io", "mailer", "logger", "env", "hashing", "images", "timezone",
        "pdf", "queue", "locks", "http_client", "validate", "i18n", "flags", "metrics"]
files = {}
utils = [f"utils/{u}.py" for u in UTIL]
for p in utils:
    files[p] = f'"""{os.path.basename(p)[:-3]} helper."""\n'
for m in MODS:
    for w in WORDS:
        near = random.choice([x for x in WORDS if x != w])
        files[f"app/{m}/{m}_{w}.py"] = f'"""{m} {w}."""\nHELPERS = ["{random.choice(utils)}"]\nNEXT = "app/{m}/{m}_{near}.py"\n'
    for i in range(2):
        files[f"web/pages/{m}/{m}_{i + 1}.html"] = f'<link href="../../styles/{m}.css">\n<script src="../../../{random.choice(utils)}"></script>\n'
        files[f"tests/{m}/test_{m}_{i + 1}.py"] = f'TARGET = "app/{m}/{m}_service.py"\nUSES = "{random.choice(utils)}"\n'
    files[f"web/styles/{m}.css"] = "body{}\n"
# misc/: files that belong to a module, piled in one folder
for i in range(4):
    m = MODS[i % len(MODS) if i % 3 else 0]
    name = f"misc/{m}_{random.choice(['fix', 'patch', 'tmp', 'v2', 'helper', 'check'])}_{i + 1}.py"
    a, b = random.sample(WORDS, 2)
    files[name] = f'"""Quick {m} fix: {m} {a} and {m} {b}."""\nUSES = ["app/{m}/{m}_{a}.py", "app/{m}/{m}_{b}.py"]\n'
# test_pages/: test pages of five kinds in one folder
KINDS = {"drafts": ".html", "screens": ".png", "flows": ".html", "mail": ".html", "archive": ".html"}
split = []
for i in range(15):
    kind = list(KINDS)[min(int(random.random() ** 1.6 * 5), 4)]
    name = f"test_pages/{kind[:-1]}_{i + 1:03}{KINDS[kind]}"
    files[name] = "<p>test</p>\n" if name.endswith(".html") else b"\x89PNG"
    split.append([name, f"test_pages/{kind}/{os.path.basename(name)}", "one folder per job (asked by the user)"])
for i in range(4):
    m = MODS[i % 6]
    files[f"notes/note_{i + 1:02}.md"] = f"See [the {m} views](../app/{m}/{m}_views.py).\n"
for i in range(3):
    files[f"new folder/widget_{i + 1}.js"] = "export {}\n"
    files[f"web/pages/home_{i + 1}.html"] = f'<script src="../../new folder/widget_{i + 1}.js"></script>\n'
files["README.md"] = "# market-web\n\nHelpers live in `utils/`. Notes: `notes/note_01.md`. Test pages: `test_pages/`.\n"
files["config/paths.json"] = json.dumps({"helpers": "utils/", "notes": "notes/", "pages": "test_pages/"}) + "\n"
files[".claude/settings.json"] = json.dumps({"hooks": {"SessionStart": [{"hooks": [{"type": "command", "command": 'python "$CLAUDE_PROJECT_DIR/utils/env.py"'}]}]}}, indent=1) + "\n"

for rel, body in files.items():
    p = os.path.join(P, *rel.split("/"))
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "wb") as f:
        f.write(body if isinstance(body, bytes) else body.encode("utf-8"))
moves = [["utils", "app/common", "shared helpers used by every module (asked by the user)"],
         ["notes", "docs/notes", "docs in one place (asked by the user)"],
         ["new folder", "web/components", "the name says what is inside (asked by the user)"]] + split
with open(os.path.join(OUT, "user_moves.json"), "w", encoding="utf-8") as f:
    json.dump(moves, f, indent=1)
print(f"{P}: {len(files)} files | user_moves.json: {len(moves)} moves")

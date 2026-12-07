"""After a move, find the places in Claude's setup that still hold old or missing paths.

Usage:
  python find_traces.py <project root> [plan.json ...] [--claude-home DIR] [--exclude TEXT ...]

Where it looks:
  project   CLAUDE.md, CLAUDE.local.md, AGENTS.md, .mcp.json, .claude/** (settings, skills, agents, commands, hooks)
  personal  ~/.claude: CLAUDE.md, skills, agents, commands, hooks, output styles, settings, scheduled tasks
  memory    this project's auto memory folder (~/.claude/projects/<project path with - for every other character>/memory)
            and an autoMemoryDirectory set in this project's .claude/settings*.json. Other projects' memory is not read.

What it reports:
  broken hook   a hook command or MCP server points at a script that does not exist. It fails without a word, so fix these first
  old path      the text still holds an old path from a plan
  missing path  the text names a path inside this project that does not exist now
"""
import glob, json, os, re, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from tree_view import values_after
from move_paths import under
from pathlib import Path

SCRIPT = r"(?:py|ps1|sh|bash|js|mjs|cjs|ts|cmd|bat|exe)"
PATHY = r"(?:py|md|json|jsonl|csv|txt|html|js|ts|ps1|sh|yml|yaml|toml|ipynb|xlsx)"


def main(argv):
    if len(argv) < 2 or argv[1] in ("-h", "--help"):
        sys.exit(__doc__)
    root = os.path.abspath(argv[1])
    ch = argv[argv.index("--claude-home") + 1:][:1] if "--claude-home" in argv else []
    home = os.path.abspath(os.path.expanduser((ch or ["~/.claude"])[0]))
    exclude = values_after(argv, "--exclude") + ["/.git/", "/node_modules/", "/backups/"]
    plans = [a for a in argv[2:] if a.endswith(".json") and a not in ch + values_after(argv, "--exclude")]
    name = os.path.basename(root)

    moves = []
    for t in plans:
        cfg = json.loads(Path(t).read_text(encoding="utf-8-sig"))
        for m in cfg.get("moves", cfg if isinstance(cfg, list) else []):
            a, b = m[0].replace("\\", "/").rstrip("/"), m[1].replace("\\", "/").rstrip("/")
            moves.append((a, b))

    er, eh = glob.escape(root), glob.escape(home)   # a folder named "site [2024]" is a name, not a glob pattern
    encoded = re.sub(r"[^A-Za-z0-9]", "-", root)   # how Claude Code names a project's folder under ~/.claude/projects
    memory_dirs = [d for d in glob.glob(f"{eh}/projects/*/memory") if os.path.basename(os.path.dirname(d)).lower() == encoded.lower()]
    for s in glob.glob(f"{er}/.claude/settings*.json"):   # a memory folder set in this project's own settings
        try:
            d = json.loads(Path(s).read_text(encoding="utf-8-sig")).get("autoMemoryDirectory")
        except (ValueError, OSError):
            continue
        if d:
            memory_dirs.append(os.path.expanduser(d))

    places = {
        "memory": [f"{glob.escape(d)}/**/*.md" for d in memory_dirs],
        "instructions": [f"{eh}/CLAUDE.md", f"{eh}/output-styles/*.md", f"{er}/CLAUDE.md", f"{er}/CLAUDE.local.md", f"{er}/AGENTS.md", f"{er}/.claude/CLAUDE.md"],
        "skills, agents, commands": [f"{eh}/skills/**/*.md", f"{eh}/skills/**/*.py", f"{eh}/agents/*.md", f"{eh}/commands/**/*.md",
                                     f"{er}/.claude/skills/**/*", f"{er}/.claude/agents/*.md", f"{er}/.claude/commands/**/*.md"],
        "hooks, settings": [f"{eh}/hooks/**/*", f"{eh}/settings*.json", f"{er}/.claude/*.json", f"{er}/.claude/hooks/**/*", f"{er}/.mcp.json"],
        "scheduled tasks": [f"{eh}/scheduled-tasks/**/*.md"],
    }

    def files(pats):
        seen = set()
        for g in pats:
            for p in glob.glob(g, recursive=True):
                r = p.replace("\\", "/")   # exclude is matched from the root (or from ~), never against the whole disk path
                for top, mark in ((root, "/"), (os.path.expanduser("~"), "~/")):
                    if under(top, p):
                        r = mark + os.path.relpath(p, top).replace("\\", "/"); break
                if p in seen or not os.path.isfile(p) or any(x in r for x in exclude) or os.path.getsize(p) > 2_000_000:
                    continue
                seen.add(p)
                yield p

    tops = sorted((d for d in os.listdir(root) if not d.startswith(".") and d not in ("node_modules",)), key=len, reverse=True)
    looks_like = re.compile(r"(?<![\w./\\-])((?:" + "|".join(re.escape(t) for t in tops) + r")/[^\s\"'`()<>|,;:*\]]*?\." + PATHY + r")(?![A-Za-z0-9_])") if tops else None

    def resolve_cmd_path(raw):
        p = raw.strip()
        for var in ('"${CLAUDE_PROJECT_DIR}"', '"$CLAUDE_PROJECT_DIR"', "${CLAUDE_PROJECT_DIR}", "$CLAUDE_PROJECT_DIR", "%CLAUDE_PROJECT_DIR%"):
            p = p.replace(var, root)
        return os.path.expanduser(p.strip("\"'"))

    def commands(obj, out):
        if isinstance(obj, dict):
            for k, v in obj.items():
                if k == "command" and isinstance(v, str):
                    out.append(v)
                elif k == "args" and isinstance(v, list):
                    out.extend(x for x in v if isinstance(x, str))
                else:
                    commands(v, out)
        elif isinstance(obj, list):
            for v in obj:
                commands(v, out)
        return out

    old_left, missing, broken = [], set(), []
    for kind, pats in places.items():
        for p in files(pats):
            try:
                t = Path(p).read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            short = p.replace(home, "~/.claude").replace(root, "<root>")
            flat = t.replace("\\\\", "/").replace("\\", "/")
            told = set()
            for a, b in moves:
                rest = flat.replace(b, "\0") if a in b else flat   # scripts -> tools/scripts: the new path holds the old one
                if "/" in a or "." in a:
                    n_old = rest.count(a)
                else:   # a top folder's bare name counts only as a path piece (`name/...`), never as a plain word
                    n_old = len(re.findall(r"(?<![\w.-])" + re.escape(a) + r"/", rest))
                if n_old:
                    old_left.append(f"[{kind}] {short}: {a}  ->  {b}"); told.add(a)
            mine = p.startswith(root) or name in t or kind == "memory"
            if mine and looks_like:
                for m in looks_like.findall(flat):
                    if any(m == a or m.startswith(a + "/") for a in told):
                        continue   # already listed under old path with its new place
                    if not os.path.exists(os.path.join(root, m)):
                        missing.add(f"[{kind}] {short}: {m}")
            if p.endswith(".json"):
                try:
                    cmds = commands(json.loads(t), [])
                except ValueError:
                    cmds = []
                for c in cmds:
                    cands = re.findall(r"\"([^\"]+\." + SCRIPT + r")\"|'([^']+\." + SCRIPT + r")'", c)
                    cands = [x or y for x, y in cands] or re.findall(r"(\S+\." + SCRIPT + r")\b", c)
                    for f in cands:
                        q = resolve_cmd_path(f)
                        if (os.path.isabs(q) or "/" in q.replace("\\", "/")) and not os.path.exists(q if os.path.isabs(q) else os.path.join(root, q)):
                            broken.append(f"[{kind}] {short}: {f}")

    print(f"root {root}")
    print(f"\n[broken hook] a command points at a script that is not there: {len(broken)} (these fail silently, fix first)")
    for x in broken:
        print("  ", x)
    print(f"\n[old path] still holds an old path from the plan: {len(old_left)}")
    for x in old_left[:60]:
        print("  ", x)
    print(f"\n[missing path] a path in this project that does not exist now: {len(missing)} (old notes, results not built yet, or really gone: give each a reason)")
    for x in sorted(missing)[:60]:
        print("  ", x)
    print("\nCheck by hand (this tool cannot see them): published pages, shortcuts (.lnk), sync apps, and old paths in the current chat.")
    return 1 if broken else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    import lang; lang.install()   # --lang ko | en
    sys.exit(main(sys.argv))

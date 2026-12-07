"""After move_paths.py fixed full paths, rename places that use only the folder or file name as a path piece:
"shop_list_final/x.csv" and DATA / "shop_list_final".

Usage:
  python rename_bare_names.py plan.json                      dry run: every file and line it would change
  python rename_bare_names.py plan.json --apply              rename, and with log_dir in the plan write an undo file first
  python rename_bare_names.py plan.json --undo LOG.bare.json           dry run: the folder, files and lines the undo would write
  python rename_bare_names.py plan.json --undo LOG.bare.json --apply   put back what --apply changed (the same plan, its log_dir)

Uses the same plan.json as move_paths.py. A bare name is renamed only where it is shaped like a path piece:
followed by / or \\ ("data\\n" counts only when the entry after the backslash exists), or quoted as a piece of a joined
path: ROOT / "name" in Python, or a later argument of join(...), joinpath(...), resolve(...) or Path(...) on the same line.
A name with a path before it (other/settings/x), a dot after it (settings.json), a number name (2024/11/27 is a date),
a key or argument ({"settings": 1}, get("x", "settings")) or a word stays. Those are listed for you.
Use it for distinctive names renamed one way: a name renamed two ways (web/assets -> static, api/assets -> files) stops.
Only files inside the root are touched: outside it a bare name may belong to another project.
The undo file keeps only the spots it changed (place, new piece, old piece), never whole texts, so no secret is copied.
"""
import hashlib, json, os, re, sys, time

digest = lambda t: hashlib.sha256(t.encode("utf-8")).hexdigest()
JOIN_CALL = re.compile(r"(?:\bjoin|\bjoinpath|\bresolve|\bPath|\bPure\w*Path)\s*$")


def in_join(t, k):
    """The comma at k sits inside join(...), joinpath(...) or Path(...) on the same line."""
    start, depth = t.rfind("\n", 0, k) + 1, 0
    for i in range(k - 1, start - 1, -1):
        if t[i] == ")":
            depth += 1
        elif t[i] == "(":
            if not depth:   # ", ".join(...) glues words; "/".join(...) builds a path
                glue = re.search(r"([\"'])([^\"']*)\1\.join\s*$", t[start:i])
                return glue.group(2) in ("/", "\\\\") if glue else bool(JOIN_CALL.search(t[start:i]))
            depth -= 1
    return False


def renames(plan):
    """(old name, new name, old path, new path) for each move that renames an entry and keeps the folder around it."""
    parent = lambda x: x.rsplit("/", 1)[0] if "/" in x else ""
    return [(a.split("/")[-1], b.split("/")[-1], a, b) for a, b in plan.moves
            if parent(a) == parent(b) and a.split("/")[-1] != b.split("/")[-1]]


def undo(plan, log_path, apply):
    """Put back each spot --apply changed, only in files nothing changed since (else they are listed). Writes only with --apply.
    The root and the names come from the plan, not the undo file: a planted undo file cannot aim at other folders or words."""
    from move_paths import read_text, write_text, under, is_link, inside_root
    from tree_view import SECRET_LINE
    log_path = os.path.abspath(log_path)
    root = plan.root
    real = os.path.normcase(os.path.realpath(root))
    tops = (os.path.normcase(os.path.realpath(os.path.expanduser("~"))), os.path.normcase(os.path.splitdrive(real)[0] + os.sep))
    if (not plan.log_dir or not inside_root(plan, plan.log_dir) or real in tops
            or os.path.normcase(os.path.dirname(log_path)) != os.path.normcase(os.path.normpath(plan.at(plan.log_dir)))):
        sys.exit("[stop] this undo file is not in the log_dir of this plan, inside its root. Nothing was written.")
    with open(log_path, encoding="utf-8") as f:
        log = json.load(f)
    pairs = {(y, x) for x, y, *_ in renames(plan)}   # (new, old) as --apply wrote them
    print(f"undo writes under: {root}")
    todo = []
    for rel, rec in log["files"].items():   # every path and name is checked before the first write
        p = os.path.normpath(os.path.join(root, rel))
        if os.path.isabs(rel) or p == root or not under(root, p) or is_link(p) or not under(real, os.path.realpath(p)):
            sys.exit(f"[stop] {rel} is outside the root or a link. Nothing was written.")
        if any((new, old) not in pairs for _, new, old in rec["spots"]):
            sys.exit(f"[stop] {rel}: the undo file puts back a name this plan never renamed. Nothing was written.")
        todo.append((rel, p, rec))
    back, changed = 0, []
    for rel, p, rec in todo:
        try:
            t = read_text(p)
        except (UnicodeDecodeError, OSError):
            changed.append(rel); continue
        if digest(t) != rec["after"] or any(t[at:at + len(new)] != new for at, new, _ in rec["spots"]):
            changed.append(rel); continue
        now = t
        for at, new, old in sorted(rec["spots"], reverse=True):
            t = t[:at] + old + t[at + len(new):]
        print(f"   {rel}: {len(rec['spots'])} places")
        for y in [b for a, b in zip(now.splitlines(), t.splitlines()) if a != b][:3]:   # the lines it will write, as the forward run shows
            print(f"      {'(hidden: looks like a key)' if SECRET_LINE.search(y) else y.strip()[:100]}")
        if apply:
            write_text(p, t)
        back += 1
    print(f"undo: put back {back} files" if apply else f"undo dry run: would put back {back} files. Read the folder above, then add --apply.")
    for rel in changed:
        print(f"   changed since, left as it is: {rel}")
    return 1 if changed else 0


def main(argv):
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    if len(argv) < 2 or argv[1].startswith("--"):
        sys.exit(__doc__)
    from move_paths import ESCAPE, Plan, read_text, write_text, under, inside_root
    from tree_view import SECRET_LINE
    plan = Plan(argv[1]); apply = "--apply" in argv
    if "--undo" in argv:
        k = argv.index("--undo")
        if k + 1 >= len(argv):
            sys.exit(__doc__)
        return undo(plan, argv[k + 1], apply)
    if plan.log_dir and not inside_root(plan, plan.log_dir):
        sys.exit(f"[stop] log_dir {plan.log_dir} is outside the root. Fix the plan first.")
    parent = lambda x: x.rsplit("/", 1)[0] if "/" in x else ""
    renamed = renames(plan)   # only a rename in place: a piece "old" can become "new" only when the folder around it stays the same
    numbers = sorted({x for x, *_ in renamed if x.isdigit()})
    renamed = [r for r in renamed if not r[0].isdigit()]
    ways = {}
    for x, y, *_ in renamed:
        ways.setdefault(x, set()).add(y)
    two = {x: sorted(v) for x, v in ways.items() if len(v) > 1}
    if two:
        for x, v in two.items():
            print(f"   {x} -> {' / '.join(v)}")
        sys.exit("[stop] a name is renamed two ways. Put those moves in separate plans and run this once for each.")
    if numbers:
        print(f"number names left alone (they read as dates and values): {', '.join(numbers)}")
    elsewhere = [(a, b) for a, b in plan.moves if parent(a) != parent(b) and a.split("/")[-1] != b.split("/")[-1]]
    if elsewhere:
        print(f"moved under another folder, not renamed here: {len(elsewhere)} (a joined piece such as ROOT / \"{elsewhere[0][0].split('/')[-1]}\""
              f" must become ROOT / {' / '.join(chr(34) + x + chr(34) for x in elsewhere[0][1].split('/'))}: fix these by hand)")
    if not renamed:
        print("no folder or file names change in place in this plan")
        return 0
    to = {x: y for x, y, *_ in renamed}
    homes = {}   # where a renamed entry lives, before or after move_paths.py ran: "data\new" is a path only if "new" is there
    for x, _, a, b in renamed:
        homes.setdefault(x, []).extend([plan.at(a), plan.at(b)])
    names = "|".join(re.escape(a) for a in sorted(to, key=len, reverse=True))
    piece = re.compile(r"(?<![\w\-./\\@~$:])(" + names + r")(?=[/\\])")                       # name/...
    joined = re.compile(r"([/,])(\s?[\"'])(" + names + r")(?=[\"'])")                       # / "name"   , "name"
    loose = re.compile(r"(?<![\w\-])(" + names + r")(?![\w\-])")

    def spots_in(t, p):
        py = p.lower().endswith((".py", ".pyw", ".ipynb"))
        found = []
        for m in piece.finditer(t):
            e = ESCAPE.match(t, m.end())
            if not (e and not any(os.path.exists(os.path.join(h, e.group(1))) for h in homes[m.group(1)])):
                found.append((m.start(1), m.group(1)))
        for m in joined.finditer(t):   # ROOT / "name" is Python only; a quoted name after a comma only inside a join call
            if (py if m.group(1) == "/" else in_join(t, m.start(1))):
                found.append((m.start(3), m.group(3)))
        out, spots, last, shift = [], [], 0, 0
        for s, x in sorted(found):
            out += [t[last:s], to[x]]
            spots.append([s + shift, to[x], x]); shift += len(to[x]) - len(x); last = s + len(x)
        return "".join(out) + t[last:], spots

    files, _ = plan.text_files()
    total, touched, left, away, changes = 0, [], 0, 0, {}
    for p in files:
        try:
            t = read_text(p)
        except (UnicodeDecodeError, OSError):   # not UTF-8, or locked
            continue
        new, spots = spots_in(t, p)
        if spots and not under(plan.root, p):   # an "outside" file: report, never rename
            away += len(spots); continue
        left += len(loose.findall(new))
        if spots:
            total += len(spots); touched.append((plan.rel(p), new, spots)); changes[p] = (new, spots)
    print(("applied" if apply else "dry run") + f": bare names as path pieces {total} places in {len(touched)} files")
    for rel, new, spots in touched[:40]:   # each place with its line, so a key or a word renamed by mistake shows before --apply
        print(f"   {len(spots):4} {rel}")
        for at, _, _ in spots[:3]:
            line = new.count("\n", 0, at) + 1
            y = new.splitlines()[line - 1]
            print(f"      line {line}: {'(hidden: looks like a key)' if SECRET_LINE.search(y) else y.strip()[:100]}")
    if away:
        print(f"outside the root: {away} places left alone (they may belong to another project). Look at them by hand.")
    if left:
        print(f"left alone: {left} other uses of the old names (words, labels, file names, paths under another folder). Look at them by hand.")
    if apply and changes:
        if plan.log_dir:   # the undo file goes to disk before any text is touched
            where = plan.at(plan.log_dir); os.makedirs(where, exist_ok=True)
            stem = time.strftime("%Y%m%d_%H%M%S") + "_bare-names"; name, k = stem, 2
            while os.path.exists(os.path.join(where, name + ".bare.json")):   # two runs in one second keep both undo files
                name = f"{stem}~{k}"; k += 1
            log = os.path.join(where, name + ".bare.json")
            data = {"root": os.path.relpath(plan.root, where).replace("\\", "/"), "renamed": [[x, y] for x, y, *_ in renamed],
                    "files": {plan.rel(p): {"after": digest(new), "spots": spots} for p, (new, spots) in changes.items()}}
            with open(log, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=1)
            print(f"undo: python rename_bare_names.py {argv[1]} --undo {log} --apply")
        else:
            print("no log_dir in the plan: no undo file is written. Commit (or copy the folder) first.")
        failed = []
        for p, (new, _) in changes.items():
            try:
                write_text(p, new)
            except OSError as e:   # locked or read-only: the others are written, and the undo file covers them
                failed.append(f"{plan.rel(p)} ({e.__class__.__name__})")
        if failed:
            print(f"[warning] could not write {len(failed)} files, they keep the old names:")
            for x in failed[:20]:
                print("   ", x)
            return 1
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))   # python -I leaves the script folder off the path
    import lang; lang.install()   # --lang ko | en
    sys.exit(main(sys.argv))

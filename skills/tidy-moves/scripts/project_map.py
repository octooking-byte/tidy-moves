"""Project map: one file that tells what lives in which folder, and where moved things went.

Usage:
  python project_map.py <root> [--out PROJECT_MAP.md] [--archive NAME ...] [--log-dir docs/moves] [--depth 2]
  python project_map.py <root> --find WORD          print only the folders and files whose path or note has WORD

--archive NAME ...  folders with exactly these names are archives. Without it: any folder with "archive" in its name,
                    or named attic or deprecated (the same rule tree_view.py uses).

It writes PROJECT_MAP.md and PROJECT_MAP.json (generated: do not edit by hand, run it again).
Notes are never made up. They come from, in this order:
  1) the row for that name in the parent folder's README table
  2) the first plain sentence of the folder's own README
  3) the first line of the file (docstring, comment, title)
A blank note means the file has none. The fix is one line at the top of that file, not a guess in the map.
"""
import glob, json, os, re, sys, time
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from tree_view import SECRET_LINE, in_archive, is_link, values_after

SKIP = {".git", "node_modules", "__pycache__", ".venv", "venv", "dist", "build", ".next", ".cache"}
NOTE_EXT = (".py", ".md", ".txt", ".html", ".js", ".ts", ".ps1", ".sh", ".csv")


def head(p, n):
    with open(p, encoding="utf-8", errors="ignore") as f:
        return f.read(n)


def cut(s, n=110):
    if len(s) <= n:
        return s
    s = s[:n]
    if s.count("`") % 2:   # never cut inside `a/path`
        s = s[:s.rfind("`")].rstrip(" ,(")
    return s + "..."


SECRET_NAME = re.compile(r"(?i)(^\.env|secret|credential|passw|token|apikey|api_key|\.pem$|\.key$|\.p12$|id_rsa|id_ed25519)")
PERSONAL = re.compile(r"(?ai)\b\d{2,6}-\d{2,6}-\d{4,7}\b|\b01[016789][-. ]?\d{3,4}[-. ]?\d{4}\b"   # phone, ID, email or account numbers
                      r"|\b\d\d(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])[- ]?[1-8]\d{6}\b|[\w.+-]+@[\w-]+(?:\.[\w-]+)*\.[a-z]{2,}\b"
                      r"|(?:계좌|통장|account|acct|iban)\D{0,12}\d[\d -]{8,18}\d")
# shortcut: an account number with no account word, or a csv row with no number-only cell (Kim,35세,Seoul), still shows; add a rule when a real map leaks one
CSV_DATA = re.compile(r"(?:^|[,;\t])\s*\+?\d[\d.:/%() +-]*(?=[,;\t]|$)")   # a cell that is only a number: data; 2026팀 is a name
# shortcut: a header with bare year columns (2017,2018) reads as data and shows no note, split header words from years if users miss them


def first_line(p):
    """The note PROJECT_MAP.md shows for a file. The map is often committed, so a link, a secret-named file
    or a line shaped like a key, a token or personal numbers gives no note at all."""
    if not p.endswith(NOTE_EXT) or SECRET_NAME.search(os.path.basename(p)) or is_link(p):
        return ""
    note = _first_line(p)
    return "" if SECRET_LINE.search(note) or PERSONAL.search(note) else note


def shown(s):
    """A whole line is checked before it is cut to fit the map, so a number at the cut cannot leak half."""
    return "" if PERSONAL.search(s) else cut(re.sub(r"\s+", " ", s))


def _first_line(p):
    try:
        t = head(p, 4000)
    except OSError:
        return ""
    m = re.search(r"<title>([^<]+)</title>", t)
    if m and m.group(1).strip():
        return m.group(1).strip()
    if p.endswith(".py"):
        m = re.search(r'\A(?:\s|#[^\n]*\n)*[rRuU]?("""|\'\'\')(.+?)\1', t, re.S)
        if m:
            lines = [x.strip() for x in m.group(2).strip().splitlines() if x.strip()]
            if lines:
                return shown(lines[0])
    for line in t.splitlines():
        s = line.strip()
        if re.search(r"coding[:=]|^#!|^<|^\{|^\[|__\w+__|^@|^import |^from |^(?:const|let|var|use) ", s):
            continue
        s = s.lstrip("#/*\"' -").strip()
        if len(s) < 4:
            continue
        if p.endswith(".csv"):   # a header names the columns; a first row of numbers is someone's data
            return "" if CSV_DATA.search(s.replace('"', "")) or PERSONAL.search(s) else "table: " + s[:60]   # "2024-01-03" quoted is still a number
        return shown(s)
    return ""


def readme_line(folder):
    p = os.path.join(folder, "README.md")
    if not os.path.exists(p):
        return ""
    inside = False
    for line in head(p, 3000).splitlines()[1:]:
        s = line.strip()
        if "<!-- tidy-moves:" in s:   # generated tables are not a description of the folder
            inside = "start" in s
            continue
        if s and not inside and not s.startswith(("#", "|", "```", "-", ">", "<!--", "!", "[", "_")):
            m = re.match(r"(.{20,200}?[.!?。다](?:\s|$))", s)
            return "" if SECRET_LINE.search(s) or PERSONAL.search(s) else (m.group(1).strip() if m else s[:200])
    return ""


def table_note(parent, name):
    """The README row whose first cell is exactly this name (one or two levels up). Rows between
    tidy-moves markers are generated tables, not notes, so they are skipped."""
    for up, want in ((parent, name), (os.path.dirname(parent), f"{os.path.basename(parent)}/{name}"), (os.path.dirname(parent), name)):
        p = os.path.join(up, "README.md")
        if not os.path.exists(p):
            continue
        inside = False
        for line in Path(p).read_text(encoding="utf-8", errors="ignore").splitlines():
            if "<!-- tidy-moves:" in line:
                inside = "start" in line
                continue
            if inside or not line.startswith("|"):
                continue
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if len(cells) < 2:
                continue
            m = re.match(r"`([^`]+)`", cells[0])
            if m and m.group(1).rstrip("/") == want and cells[1] and not cells[1].startswith("---"):
                return "" if SECRET_LINE.search(cells[1]) or PERSONAL.search(cells[1]) else cut(cells[1])
    return ""


def main(argv):
    if len(argv) < 2 or argv[1] in ("-h", "--help"):
        sys.exit(__doc__)
    root = os.path.abspath(argv[1])
    opt = lambda k, d: argv[argv.index(k) + 1] if k in argv else d
    out = os.path.join(root, opt("--out", "PROJECT_MAP.md")); data = os.path.splitext(out)[0] + ".json"
    named = {a.lower() for a in values_after(argv, "--archive")}   # no names given: the rule tree_view.py uses
    log_dir = opt("--log-dir", "docs/moves"); depth = int(opt("--depth", "2"))

    if "--find" in argv:
        word = opt("--find", "").lower()
        if not os.path.exists(data):
            sys.exit(f"[stop] no map yet. Build it first: python project_map.py {argv[1]}")
        for x in json.loads(Path(data).read_text(encoding="utf-8"))["items"]:
            if word in (x["path"] + " " + x["note"]).lower():
                print(f"{'[dir]' if x['kind'] == 'folder' else '     '} {x['path']} - {x['note']} [{x['state']}]")
        return 0

    is_archive = (lambda rel: any(part.lower() in named for part in rel.split("/"))) if named else in_archive
    shelves = sorted(d for d in os.listdir(root) if os.path.isdir(os.path.join(root, d)) and not d.startswith(".") and d not in SKIP)
    items = []
    rel_out = os.path.relpath(out, root).replace("\\", "/")
    lines = ["# Project map: what lives where", "",
             "Generated, do not edit by hand. Rebuild from the project folder: `python project_map.py .` | search: add `--find WORD`",
             f"Built: {time.strftime('%Y-%m-%d %H:%M')}. Notes come from README tables and the first line of each file. A blank note means the file has none.", "",
             "## Top folders", "", "| folder | what it holds | state |", "|---|---|---|"]
    for d in shelves:
        note = readme_line(os.path.join(root, d)) or table_note(root, d); state = "archive" if is_archive(d) else "in use"
        lines.append(f"| `{d}/` | {note} | {state} |"); items.append({"path": d + "/", "kind": "folder", "note": note, "state": state})
    loose = sorted(f for f in os.listdir(root) if os.path.isfile(os.path.join(root, f)) and f != os.path.basename(out) and f != os.path.basename(data))
    if loose:
        lines += ["", "## Files at the top", ""]
        for f in loose:
            note = table_note(root, f) or first_line(os.path.join(root, f))
            lines.append(f"- `{f}`" + (f" - {note}" if note else "")); items.append({"path": f, "kind": "file", "note": note, "state": "in use"})
    for d in shelves:
        lines += ["", f"## {d}", ""]
        for here, dirs, names in os.walk(os.path.join(root, d)):
            dirs[:] = sorted(x for x in dirs if x not in SKIP and not x.startswith("."))
            r = os.path.relpath(here, root).replace("\\", "/"); level = r.count("/")
            state = "archive" if is_archive(r) else "in use"
            if level > depth:
                dirs[:] = []; continue
            if r != d:
                note = table_note(os.path.dirname(here), os.path.basename(here)) or readme_line(here)
                lines += ["", f"### `{r}/`" + (f" - {note}" if note else ""), ""]
                items.append({"path": r + "/", "kind": "folder", "note": note, "state": state})
            shown = sorted(n for n in names if n.lower() != "readme.md")
            if level >= depth or len(shown) > 40:   # deep or crowded folders get a count only
                if shown:
                    lines.append(f"- {len(shown)} files" + (" (see this folder's README)" if os.path.exists(os.path.join(here, "README.md")) else ""))
                continue
            for n in shown:
                note = table_note(here, n) or first_line(os.path.join(here, n))
                lines.append(f"- `{n}`" + (f" - {note}" if note else ""))
                items.append({"path": f"{r}/{n}", "kind": "file", "note": note, "state": state})

    rows = []   # every move in time order: archive moves.json first, then the logs by name (they start with the date)
    logs = [t for t in glob.glob(os.path.join(glob.escape(root), "**", "moves.json"), recursive=True)   # another app's moves.json is not ours
            if is_archive(os.path.relpath(os.path.dirname(t), root).replace("\\", "/"))] + sorted(
        (t for t in glob.glob(os.path.join(glob.escape(root), *log_dir.split("/"), "*.json")) if not t.endswith(".undo.json")),
        key=lambda t: (os.path.basename(t)[:15], os.path.basename(t).count("-undo"), t))   # in one second, the undo run comes after its run
    for t in logs:
        try:
            x = json.loads(Path(t).read_text(encoding="utf-8-sig"))
        except (ValueError, OSError):
            continue
        x = x.get("moves", []) if isinstance(x, dict) else x
        for row in x if isinstance(x, list) else []:
            a, b = (row.get("old"), row.get("new")) if isinstance(row, dict) else (row[:2] if isinstance(row, list) and len(row) > 1 else (0, 0))
            if isinstance(a, str) and isinstance(b, str) and a and b:
                rows.append((a.rstrip("/"), b.rstrip("/"), os.path.relpath(t, root).replace("\\", "/")))

    # Walk the moves from the newest back. `final` maps a place to where it ends up after every later move,
    # so each move is resolved once (a plain loop over all later moves costs N x N on big logs).
    final, last = {}, {}

    def resolve(n):
        for _ in range(len(rows) + 1):
            if n in final:
                n = final[n]; continue
            parts = n.split("/")
            hit = next(("/".join(parts[:k]) for k in range(len(parts) - 1, 0, -1) if "/".join(parts[:k]) in final), None)
            if hit is None:
                return n
            n = final[hit] + n[len(hit):]
        return n
    for o, n, t in reversed(rows):
        dest = resolve(n)
        if o not in last:   # the newest move of an old place wins
            last[o] = (dest, t)
        final[o] = dest
    moved = [(o, n, t) for o, (n, t) in reversed(list(last.items())) if o != n]   # moved and moved back: nothing to look for
    if moved:
        lines += ["", "## Moved: look here when the old place is empty", "", "| old place | now | log |", "|---|---|---|"]
        lines += [f"| `{a}` | `{b}`{'' if os.path.exists(os.path.join(root, b)) else ' (not found)'} | {t} |" for a, b, t in moved]
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")
    with open(data, "w", encoding="utf-8") as f:
        json.dump({"built": time.strftime("%Y-%m-%d %H:%M"), "items": items, "moved": [{"old": a, "new": b} for a, b, _ in moved]},
                  f, ensure_ascii=False, indent=0)
    blank = sum(1 for x in items if not x["note"])
    print(f"map -> {rel_out} | items {len(items)} | blank notes {blank} | moved {len(moved)} (not found now: {sum(1 for _, b, _ in moved if not os.path.exists(os.path.join(root, b)))})")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    import lang; lang.install()   # --lang ko | en
    sys.exit(main(sys.argv))

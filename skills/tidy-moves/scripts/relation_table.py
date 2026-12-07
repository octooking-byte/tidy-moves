"""Who writes and who reads: read the tool code and print which tool folder writes or reads which data folder.

Hand-written "this tool feeds that folder" sentences go stale. This table is never written by hand.

Usage (from anywhere):
  python relation_table.py <root> --tools scripts --data data/processed                   print the tables
  python relation_table.py <root> --tools scripts --data data/processed --write README.md data/README.md
  python relation_table.py <root> --tools scripts --data data/processed --check README.md data/README.md   (exit 1 if stale)

README markers (the lines between them are replaced):
  <!-- tidy-moves:tools start --> ... <!-- tidy-moves:tools end -->    one row per tool folder
  <!-- tidy-moves:data start -->  ... <!-- tidy-moves:data end -->     one row per data folder

How it decides (a best guess, see "cannot see" at the end):
  docstrings and comments are ignored; a line that names a data folder (or a variable set to one) is a
  write if it has a write call (write_text, json.dump, to_csv, open(..., "w"), ...), a read if it has a read call.
"""
import ast, io, os, re, sys, tokenize
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from tree_view import values_after

WRITE = re.compile(r"write_text|write_bytes|\.write\(|json\.dump\(|\.to_csv\(|\.to_excel\(|\.to_parquet\(|\.save\(|open\([^)]*['\"][wax]b?\+?['\"]|shutil\.(copy|move)|\.mkdir\(|\.rename\(|os\.replace\(|\.replace\([^,()]*\)|savefig")
READ = re.compile(r"read_text|read_bytes|json\.load\(|open\(|read_csv|read_excel|read_parquet|glob\(|\.exists\(|iterdir|listdir|DictReader|load_workbook|import_module|spec_from_file_location")


def code_lines(path):
    src = Path(path).read_text(encoding="utf-8", errors="ignore")
    drop = set()
    try:
        for node in ast.walk(ast.parse(src)):
            if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and node.body:
                first = node.body[0]
                if isinstance(first, ast.Expr) and isinstance(getattr(first, "value", None), ast.Constant) and isinstance(first.value.value, str):
                    drop |= set(range(first.lineno, (first.end_lineno or first.lineno) + 1))
    except SyntaxError:
        pass
    lines = src.splitlines()
    try:
        for tok in tokenize.generate_tokens(io.StringIO(src).readline):
            if tok.type == tokenize.COMMENT:
                r, c = tok.start
                lines[r - 1] = lines[r - 1][:c]
    except (tokenize.TokenError, IndentationError):
        pass
    return [l for n, l in enumerate(lines, 1) if n not in drop and l.strip()]


def main(argv):
    def opt(name):
        return argv[argv.index(name) + 1] if name in argv and argv.index(name) + 1 < len(argv) else None
    if len(argv) < 2 or argv[1] in ("-h", "--help") or not opt("--tools") or not opt("--data"):
        sys.exit(__doc__)
    root = os.path.abspath(argv[1]); tools, data = opt("--tools").strip("/"), opt("--data").strip("/")
    targets = values_after(argv, "--write") + values_after(argv, "--check")

    data_dir = os.path.join(root, *data.split("/"))
    if not os.path.isdir(data_dir):
        sys.exit(f"[stop] no such data folder under the root: {data}")
    boxes = sorted(d for d in os.listdir(data_dir) if os.path.isdir(os.path.join(data_dir, d)) and not d.startswith((".", "__")))
    last = re.escape(data.split("/")[-1])
    box_pat = {b: re.compile(rf"{last}['\"]?\s*[/,]\s*['\"]?{re.escape(b)}(?:/|['\"]|$)|['\"]{re.escape(b)}/|{re.escape(data)}/{re.escape(b)}(?:/|['\"\s]|$)", re.I) for b in boxes}

    def boxes_in(line):
        return {b for b, pat in box_pat.items() if pat.search(line)}

    rel = {}
    for here, dirs, names in os.walk(os.path.join(root, *tools.split("/"))):
        dirs[:] = [d for d in dirs if not d.startswith(("__", "."))]
        for f in names:
            if not f.endswith(".py"):
                continue
            r = os.path.relpath(os.path.join(here, f), os.path.join(root, *tools.split("/"))).replace("\\", "/")
            folder = r.split("/")[0] if "/" in r else "(top)"
            lines = code_lines(os.path.join(here, f)); var = {}
            for l in lines:
                m = re.match(r"\s*([^\W\d]\w*)\s*=\s*(.+)", l); b = boxes_in(l)
                if m and b and not WRITE.search(m.group(2)) and not READ.search(m.group(2)):
                    var[m.group(1)] = var.get(m.group(1), set()) | b
            for l in lines:
                b = boxes_in(l)
                for v, bs in var.items():
                    if re.search(rf"(?<!\w){re.escape(v)}(?!\w)", l) and not re.match(rf"\s*{re.escape(v)}\s*=(?!=)", l):
                        b |= bs
                kind = "write" if b and WRITE.search(l) else ("read" if b and READ.search(l) else None)
                for x in (b if kind else ()):
                    rel.setdefault((folder, x), {"write": set(), "read": set()})[kind].add(f)

    num = lambda s: (re.match(r"(\d+)[_-]", s) or [None, None])[1]
    note = "_Made by `relation_table.py` from the tool code. Do not edit by hand. Pairs with the same number are bold._"
    tool_rows = ["| tool folder | writes | only reads |", "|---|---|---|"]
    for d in sorted({d for d, _ in rel}, key=lambda d: (num(d) is None, int(num(d) or 0), d)):
        w = sorted(c for (dd, c), v in rel.items() if dd == d and v["write"])
        r = sorted(c for (dd, c), v in rel.items() if dd == d and v["read"] and not v["write"])
        bold = lambda c: f"**{c}**" if num(c) and num(c) == num(d) else c
        tool_rows.append(f"| `{d}` | {' / '.join(map(bold, w)) or '-'} | {' / '.join(r) or '-'} |")
    data_rows = ["| data folder | written by | only read by |", "|---|---|---|"]
    for c in boxes:
        w = sorted({d for (d, cc), v in rel.items() if cc == c and v["write"]})
        r = sorted({d for (d, cc), v in rel.items() if cc == c and v["read"] and not v["write"]})
        data_rows.append(f"| `{c}` | {' / '.join(w) or '-'} | {' / '.join(r) or '-'} |")
    blocks = {"tools": [note, ""] + tool_rows, "data": [note, ""] + data_rows}

    if not targets:
        for k, v in blocks.items():
            print(f"## by {k}"); print("\n".join(v)); print()
        print("Cannot see: paths passed in as function arguments, path variables made in another file, folder names glued from pieces.")
        return 0
    stale, marked = [], set()
    for r in targets:
        p = os.path.join(root, r); t = Path(p).read_bytes().decode("utf-8"); new = t
        nl = "\r\n" if "\r\n" in t else "\n"   # only the table is written: the rest of the file keeps its own line endings
        for k, v in blocks.items():
            s, e = f"<!-- tidy-moves:{k} start -->", f"<!-- tidy-moves:{k} end -->"
            if s in new and e in new and new.index(e) > new.index(s):
                marked.add(r)
                i, j = new.index(s) + len(s), new.index(e)
                new = new[:i] + nl + nl.join(v) + nl + new[j:]
        if new != t:
            stale.append(r)
            if "--write" in argv:
                Path(p).write_bytes(new.encode("utf-8"))
    bare = [r for r in targets if r not in marked]
    if bare:
        print("no table markers in:", ", ".join(bare), "(add <!-- tidy-moves:tools start --> and <!-- tidy-moves:tools end -->)")
    if "--write" in argv:
        print("written:", ", ".join(stale) or "nothing changed")
        return 1 if bare else 0
    if bare:
        return 1
    if stale:
        print("stale tables:", ", ".join(stale), "(run again with --write)")
        return 1
    print("tables match the code")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    import lang; lang.install()   # --lang ko | en
    sys.exit(main(sys.argv))

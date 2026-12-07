"""Folder tree on one page: every folder down to a depth with its file count, plus warnings for
folders that pile up too many files directly inside and folders whose name says nothing.

Usage:
  python tree_view.py <root> [--depth 2] [--crowded 40] [--exclude NAME ...]

move_paths.py --apply calls it right before and right after moving, and writes both trees into the move log,
so every tidy ends with a before and after picture of the whole project.
"""
import os, re, sys
from collections import defaultdict

SECRET_LINE = re.compile(r"(?i)(api[_-]?key|secret|token|passw|pwd|private[_ -]?key|credential|access[_-]?key|BEGIN [A-Z ]*PRIVATE"
                         r"|\bsk-[A-Za-z0-9_-]{8,}|\bghp_[A-Za-z0-9]{8,}|\bAKIA[0-9A-Z]{12,}|\bxox[abp]-"
                         r"|\b[rsp]k_(live|test)_|\bAIza[0-9A-Za-z_-]{20,}|\bgithub_pat_|\bBearer\s+\S{8,}|://[^/\s:@]+:[^@\s/]+@)")   # a line never shown or copied
SKIP = {".git", "node_modules", "__pycache__", ".venv", "venv", ".next", ".cache"}
VAGUE = re.compile(r"^(misc|temp|tmp|new[ _-]?folder|untitled|stuff|etc|other|others|final[ _-]?\w*|backup[ _-]?\w*|old|copy|copy of .*|새 폴더|새폴더|기타|임시|최종\w*)$", re.I)


ARCHIVE = re.compile(r"^_?(archive|archived|attic|deprecated|보관)$|archive|보관", re.I)


def is_link(p):
    """p is a link or a Windows junction (islink misses junctions before Python 3.12)."""
    n = lambda x: os.path.normcase(x)
    return n(os.path.realpath(p)) != n(os.path.join(os.path.realpath(os.path.dirname(p)), os.path.basename(p)))


def in_archive(rel):
    """Archive folders are piles on purpose: nothing inside them is flagged."""
    return any(ARCHIVE.search(part) for part in rel.split("/"))


def scan(root, exclude=()):
    """Files directly inside each folder (rel path, "" = root) and the folders that exist."""
    direct, folders = defaultdict(int), set()
    for here, dirs, names in os.walk(root):
        rel = os.path.relpath(here, root).replace("\\", "/")
        rel = "" if rel == "." else rel
        if rel and any(part in SKIP or part in exclude for part in rel.split("/")):
            dirs[:] = []
            continue
        dirs[:] = [d for d in dirs if d not in SKIP and d not in exclude and not is_link(os.path.join(here, d))]   # a junction may lead anywhere
        folders.add(rel)
        direct[rel] += len(names)
    return direct, folders


def total_under(direct):
    total = defaultdict(int)
    for rel, n in direct.items():
        parts = rel.split("/") if rel else []
        for k in range(len(parts) + 1):
            total["/".join(parts[:k])] += n
    return total


def render(root, direct, folders, depth=2, crowded=40, compare=None):
    """ASCII tree to `depth` levels. compare = (direct, folders) of the other moment, to show +/- per folder."""
    total = total_under(direct)
    other = total_under(compare[0]) if compare else None
    kids = defaultdict(list)
    for f in folders:
        if f:
            parent = f.rsplit("/", 1)[0] if "/" in f else ""
            kids[parent].append(f)
    sub_count = defaultdict(int)   # folders below each folder, added up the ancestor chain (not every pair)
    for f in folders:
        parts = f.split("/") if f else []
        for k in range(len(parts)):
            sub_count["/".join(parts[:k])] += 1
    lines = [f"{os.path.basename(os.path.abspath(root)) or root}/   files {total['']:,} | folders {len(folders) - 1:,}"]

    def note(f):
        bits = []
        if other is not None:
            d = total[f] - other.get(f, 0)
            if d:
                bits.append(f"{d:+,}")
        if in_archive(f):
            return ("   " + " | ".join(bits + ["archive"])) if f.count("/") == 0 or bits else ""
        if direct[f] > crowded:
            bits.append(f"!! {direct[f]:,} files directly here")
        name = f.rsplit("/", 1)[-1]
        if VAGUE.match(name):
            bits.append("!! name says nothing" if total[f] else "empty, name says nothing")
        elif not total[f]:
            bits.append("empty")
        return ("   " + " | ".join(bits)) if bits else ""

    def walk(parent, prefix, level):
        ch = sorted(kids[parent], key=lambda f: (bool(VAGUE.match(f.rsplit('/', 1)[-1])), f.lower()))
        for i, f in enumerate(ch):
            last = i == len(ch) - 1
            name = f.rsplit("/", 1)[-1] + "/"
            inside = f" ({sub_count[f]:,} folders)" if level == depth and sub_count[f] else ""
            lines.append(f"{prefix}{'└─' if last else '├─'} {name:<22} {total[f]:>8,}{inside}{note(f)}")
            if level < depth:
                walk(f, prefix + ("   " if last else "│  "), level + 1)
    walk("", "", 1)
    deep = sorted(((f, n) for f, n in direct.items() if n > crowded and f.count("/") + 1 > depth and not in_archive(f)), key=lambda x: -x[1])
    if deep:
        lines.append(f"deeper folders with more than {crowded} files directly inside: {len(deep)}")
        lines += [f"   {n:>6,}  {f}/" for f, n in deep[:8]]
    return lines


def warnings(direct, folders, crowded=40):
    piles = sorted(((f, n) for f, n in direct.items() if n > crowded and not in_archive(f)), key=lambda x: -x[1])
    vague = sorted(f for f in folders if f and VAGUE.match(f.rsplit("/", 1)[-1]) and not in_archive(f))
    return piles, vague


def values_after(argv, flag):
    """Every value after each `flag`, up to the next --option: --exclude a b  and  --exclude a --exclude b  both work."""
    out = []
    for i, a in enumerate(argv):
        if a == flag:
            for b in argv[i + 1:]:
                if b.startswith("--"):
                    break
                out.append(b)
    return out


def main(argv):
    if len(argv) < 2 or argv[1] in ("-h", "--help"):
        sys.exit(__doc__)
    root = os.path.abspath(argv[1])
    opt = lambda k, d: argv[argv.index(k) + 1] if k in argv else d
    depth, crowded = int(opt("--depth", "2")), int(opt("--crowded", "40"))
    exclude = set(values_after(argv, "--exclude"))
    direct, folders = scan(root, exclude)
    print("\n".join(render(root, direct, folders, depth, crowded)))
    piles, vague = warnings(direct, folders, crowded)
    print(f"\nfolders with more than {crowded} files directly inside: {len(piles)} | folders whose name says nothing: {len(vague)}")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))   # python -I leaves the script folder off the path
    import lang; lang.install()   # --lang ko | en
    sys.exit(main(sys.argv))

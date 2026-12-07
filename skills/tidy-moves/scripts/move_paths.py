"""Move files and folders by a plan, rewrite every text that points at the old paths, then check nothing broke.

Usage:
  python move_paths.py plan.json            dry run: count what would change, touch nothing
  python move_paths.py plan.json --apply    move, rewrite references, check, write a log
  python move_paths.py plan.json --check    move nothing, only run the checks

plan.json keys:
  root            project folder ("." = the folder this plan sits in). Paths in "moves" are relative to it
  moves           [[old, new, reason], ...]  files or folders
  search          globs under root whose text may hold paths, e.g. ["**/*.py", "**/*.md", ".claude/**/*.json", ".gitignore"]
                  ("**" skips dot folders, venv, .venv and node_modules: list ".claude/**" or "venv/**" on their own
                  to search them. Folder links are never followed)
  outside         absolute globs outside root that call these paths, e.g. ["~/.claude/hooks/*.py"].
                  These files are rewritten too: the only writes this tool makes outside root. There only paths that
                  name this project ($CLAUDE_PROJECT_DIR/..., ~/..., the absolute root, ./ and ../ links) change;
                  a bare "data/x.csv" may belong to another project and is counted as a look-alike
  exclude         skip files whose path from the root contains one of these, e.g. ["/archive/", "/.git/"]
                  (the plan file itself and log_dir are always skipped)
  check_prefixes  after moving, path strings that start with these must exist, e.g. ["data/", "tools/"]
  fix_file_roots  true: when a .py file ends up deeper or shallower, fix the __file__ climbs that leave the moved item
  log_dir         folder under root for the move log (what, why, from where to where, how to undo)
  title           short name used in the log file name
  crowded         a folder with more files than this directly inside is reported as a pile (default 40)
  tree_depth      how deep the before and after trees in the log go (default 2)
"""
import collections, glob, json, os, re, shutil, sys, time, unicodedata
from pathlib import Path
from urllib.parse import quote, unquote

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lang, result_page, tree_view   # loaded before anything moves: a plan may move this very folder
from tree_view import is_link

TEXT_LIMIT = 2_000_000
EXT = r"(?:jsonl|json|py|md|csv|txt|html|js|ts|tsx|jsx|css|yml|yaml|toml|ini|cfg|sh|ps1|ipynb|xlsx|png|jpg|jpeg|gif|svg|webp)"
STOP = set(" \t\r\n\"'`()[]{}<>,;|=*")
FILE_RELATIVE = (".md", ".markdown", ".mdx", ".html", ".htm", ".rst", ".js", ".mjs", ".cjs", ".jsx", ".ts", ".tsx", ".css", ".scss", ".vue", ".svelte")
DOT_RELATIVE = (".json", ".jsonc", ".yml", ".yaml", ".toml", ".ini", ".cfg")   # here only ./ and ../ are read from the file's folder
DOT_RELATIVE_NAMES = ("dockerfile", "containerfile")
OWN_DOT = re.compile(r"(package|(ts|js)config.*)\.json$|(docker-)?compose.*\.ya?ml$|cargo\.toml$|pyproject\.toml$|dvc\.ya?ml$")   # paths here are the file's own folder
JS_TRY = (".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", "/index.ts", "/index.tsx", "/index.js")   # extensionless imports
WEB_LINK = re.compile(r"""(?:href|src)=["']([^"']+)["']|url\(["']?([^"')]+)["']?\)|(?:from\s+|import\s*\(?\s*|require\(\s*)["'](\.\.?/[^"']+)["']""")
LINK_CTX = re.compile(r"(?:\]\(<?|href=[\"']|src=[\"']|url\([\"']?|from\s+[\"']|import\s*\(?\s*[\"']|require\(\s*[\"'])$")
REL_TOKEN = re.compile(   # 1: a quoted ./ ../ link, read to its quote ("../new folder/x.js" holds a space); 2: a bare ./ ../ path; 3: a link target
    r"(?:(?<=href=\")|(?<=href=')|(?<=src=\")|(?<=src=')|(?<=url\(\")|(?<=url\('))(\.\.?[/\\][^\"'<>\r\n]*[^\s\"'<>.:])"
    r"|(?<![\w.\-/\\%])((?:\.\.?[/\\])+[^\s\"'`()<>\[\]{},;|=*]*[^\s\"'`()<>\[\]{},;|=*.:])"
    r"|(?:\]\(<?|href=[\"']|src=[\"']|url\([\"']?)(?!\.\.?[/\\])(?![a-zA-Z][\w+.-]*:|#|/|<)([^)\s\"'>]+)")


def norm(p):
    return p.replace("\\", "/").strip().rstrip("/")


def trie_regex(words):
    """One regex for many literal strings. A plain a|b|c alternation gets slow with thousands of paths."""
    trie = {}
    for w in words:
        node = trie
        for ch in w:
            node = node.setdefault(ch, {})
        node[""] = {}

    def build(node):
        alts = [re.escape(ch) + build(node[ch]) for ch in sorted(k for k in node if k)]
        if not alts:
            return ""
        body = alts[0] if len(alts) == 1 else "(?:" + "|".join(alts) + ")"
        return "(?:" + body + ")?" if "" in node else body

    sys.setrecursionlimit(max(sys.getrecursionlimit(), 4 * max(map(len, words)) + 100))
    return build(trie)


def glob_regex(g):
    """Glob to regex: ** = any folders (not dot folders), * = any name part, ? = one character."""
    out, i = "", 0
    while i < len(g):
        if g.startswith("**/", i):
            out += r"(?:[^/.][^/]*/)*"; i += 3
        elif g.startswith("**", i):
            out += r"(?:[^/.][^/]*/)*[^/]*"; i += 2
        elif g[i] == "*":
            out += r"(?!\.)[^/]*" if (i == 0 or g[i - 1] == "/") else r"[^/]*"; i += 1
        elif g[i] == "?":
            out += r"[^/]"; i += 1
        else:
            out += re.escape(g[i]); i += 1
    return out


def read_text(p):
    with open(p, "rb") as f:
        return f.read().decode("utf-8")


def under(root, p):
    """p is root itself or inside it (paths on another drive are not)."""
    a, b = os.path.normcase(os.path.abspath(root)), os.path.normcase(os.path.abspath(p))
    try:
        return os.path.commonpath([a, b]) == a
    except ValueError:
        return False


def write_text(p, text):
    with open(p, "wb") as f:   # bytes in, bytes out: keeps CRLF and BOM as they were
        f.write(text.encode("utf-8"))


class Plan:
    def __init__(self, path):
        self.path = os.path.abspath(path)
        self.cfg = cfg = json.loads(Path(path).read_text(encoding="utf-8-sig"))
        root = os.path.expanduser(cfg["root"])   # a relative root is read from the plan file's folder ("." = next to the plan)
        self.root = os.path.abspath(root if os.path.isabs(root) else os.path.join(os.path.dirname(self.path), root))
        self.moves = [(norm(m[0]), norm(m[1])) for m in cfg.get("moves", [])]
        self.reasons = {norm(m[0]): (m[2] if len(m) > 2 else "") for m in cfg.get("moves", [])}
        self.exclude = cfg.get("exclude", ["/.git/"])
        self.prefixes = cfg.get("check_prefixes", [])
        self.log_dir = norm(cfg["log_dir"]) if cfg.get("log_dir") else None

    def at(self, rel):
        return os.path.join(self.root, *rel.split("/"))

    def rel(self, p):
        return os.path.relpath(p, self.root).replace("\\", "/")

    def shown(self, p):
        """A path for logs and output: from the root inside it, from ~ outside it (a home folder names the user)."""
        if p.startswith(self.root):
            return self.rel(p)
        home = os.path.expanduser("~")
        return ("~" + p[len(home):] if os.path.normcase(p).startswith(os.path.normcase(home)) else p).replace("\\", "/")

    def skipped_by_rule(self, p):
        """exclude strings are matched against the path from the root ("/archive/x.md"), never the whole disk path."""
        if os.path.normcase(os.path.abspath(p)) == os.path.normcase(self.path):
            return True
        inside = os.path.normcase(os.path.abspath(p)).startswith(os.path.normcase(self.root) + os.sep)
        r = "/" + self.rel(p) if inside else p.replace("\\", "/")
        if self.log_dir and inside and fold(r + "/").startswith(fold("/" + self.log_dir + "/")):
            return True
        parts = r.split("/")
        return any((x in parts) if "/" not in x else (x in r) for x in self.exclude)   # "old" = a folder or file named old

    def text_files(self):
        """Files under root that match "search", found in one walk, plus the "outside" globs."""
        pats = [norm(g) for g in self.cfg.get("search", [])]
        rx = re.compile("|".join(f"(?:{glob_regex(g)})" for g in pats)) if pats else None
        named = set()   # ".claude/**" or "venv/**" opens that folder only: node_modules below "web/**" stays shut
        for g in pats:
            parts = g.split("/")[:-1]
            for i, x in enumerate(parts):
                if any(c in x for c in "*?["):
                    break
                named.add("/".join(parts[:i + 1]))
        seen, out, skipped, ruled = set(), [], [], 0

        real_root = os.path.normcase(os.path.realpath(self.root))

        def take(p, listed=False):
            nonlocal ruled
            if p in seen:
                return
            seen.add(p)
            if self.skipped_by_rule(p):
                ruled += 1
                return
            if not listed and (is_link(p) or not under(real_root, os.path.realpath(p))):
                skipped.append((p, "a link, not followed (writing it would change the file it points at)"))
                return
            try:
                big = os.path.getsize(p) > TEXT_LIMIT
            except OSError:
                return
            (skipped.append((p, "over 2 MB, treated as generated")) if big else out.append(p))
        if rx:
            for here, dirs, names in os.walk(self.root):
                rel = os.path.relpath(here, self.root).replace("\\", "/")
                rel = "" if rel == "." else rel + "/"
                dirs[:] = [d for d in dirs if ((rel + d) in named or not (d.startswith(".") or d in tree_view.SKIP))
                           and not is_link(os.path.join(here, d))]   # venv and node_modules hold other people's code
                for n in names:
                    if rx.fullmatch(unicodedata.normalize("NFC", rel + n)):
                        take(os.path.join(here, n))
        for g in self.cfg.get("outside", []):
            for p in glob.glob(os.path.expanduser(g), recursive=True):
                if os.path.isfile(p):
                    take(os.path.abspath(p), listed=True)   # named in "outside" on purpose
        if seen and not out:
            print(f"[warning] all {len(seen)} matching files were excluded. Check the exclude list (it is matched against the path from the root).")
        return out, skipped


def inside_root(plan, x):
    """x stays in the project: no absolute form, no . or .. piece (a link before .. leads elsewhere than the text says),
    and the folder that holds it, with links and junctions resolved, is the root or under it."""
    pieces = re.split(r"[\\/]", x.rstrip("/\\"))
    if x.startswith(("/", "\\", "~")) or re.match(r"[A-Za-z]:", x) or any(s in ("", ".", "..") for s in pieces):
        return False
    root = os.path.normcase(os.path.realpath(plan.root))
    p = plan.at(x.rstrip("/\\"))
    held = os.path.normcase(os.path.join(os.path.realpath(os.path.dirname(p)), os.path.basename(p)))
    return held != root and under(root, held)


fold = (lambda s: s.lower()) if os.name == "nt" or sys.platform == "darwin" else (lambda s: s)   # Windows and macOS: "Docs" is "docs"
ESCAPE = re.compile(r"\\([abfnrtv0\"'][^\\/\"'\s]*)")   # "data\n" may be a newline, and \"data\" in a notebook a quoted word, not a folder
CJK = re.compile(r"[\u3040-\u30ff\u3130-\u318f\uac00-\ud7a3\u4e00-\u9fff]")   # Korean, Japanese and Chinese letters


def spelled(plan, rel):
    """rel is spelled as on disk. Windows and macOS also find "Data" when the folder is "data", but the texts say "data"."""
    here = plan.root
    for piece in rel.split("/"):
        try:
            names = {unicodedata.normalize("NFC", n) for n in os.listdir(here)}
        except OSError:
            return True
        if unicodedata.normalize("NFC", piece) not in names:
            return False
        here = os.path.join(here, piece)
    return True


def check_table(plan):
    olds = [a for a, _ in plan.moves]
    real = os.path.normcase(os.path.realpath(plan.root))
    if real in (os.path.normcase(os.path.realpath(os.path.expanduser("~"))), os.path.normcase(os.path.splitdrive(real)[0] + os.sep)):
        sys.exit("[stop] the root is your home folder or the top of a drive. Point the plan at one project folder.")
    if plan.cfg.get("outside"):   # files outside the project are rewritten too: say which, before anything happens
        print("also rewrites files outside the root that match: " + ", ".join(plan.cfg["outside"]))
    outside = sorted({f"{x} (outside the root)" for a, b in plan.moves for x in (a, b) if not inside_root(plan, x)})
    if plan.log_dir and not inside_root(plan, plan.log_dir):
        outside.append(f"log_dir {plan.log_dir} (outside the root)")
    if outside:   # ../x or an absolute path would move a file out of the project, where nothing checks or undoes it
        for x in outside[:20]:
            print("   ", x)
        sys.exit("[stop] every old and new path must be inside the root. Fix the plan first.")
    moving = lambda x: any(fold(x) == fold(a) or fold(x).startswith(fold(a) + "/") for a in olds)
    plan_rel = plan.rel(plan.path) if under(plan.root, plan.path) else ""
    held = ([f"log_dir {plan.log_dir}"] if plan.log_dir and moving(plan.log_dir) else []) + ([plan_rel] if plan_rel and moving(plan_rel) else [])
    if held:   # moved with the rest, old logs would be rewritten and the undo plan would land where the folder used to be
        for x in held:
            print("   ", x)
        sys.exit("[stop] the log folder and the plan file must not sit inside a folder this plan moves. Put them elsewhere first.")
    missing = [a for a in olds if not os.path.exists(plan.at(a))]
    missing += [f"{a} (the disk spells it with other capitals)" for a in olds if os.path.exists(plan.at(a)) and not spelled(plan, a)]
    taken = [b for a, b in plan.moves if os.path.exists(plan.at(b))
             and not (fold(a) == fold(b) and os.path.exists(plan.at(a)) and os.path.samefile(plan.at(a), plan.at(b)))]   # Docs -> docs on a disk that ignores capitals
    twice = sorted({a for a in olds if olds.count(a) > 1})
    spot = lambda b: os.path.normpath(plan.at(b)).lower()   # compared without case: Windows and macOS treat A.md and a.md as one file
    seats = collections.Counter(spot(b) for _, b in plan.moves)
    same_new = sorted({f"{b} (the destination of {seats[spot(b)]} moves)" for _, b in plan.moves if seats[spot(b)] > 1})
    nested = sorted({a for a in olds for b in olds if a != b and fold(a).startswith(fold(b) + "/")})
    chained = sorted({f"{b} (lands inside {o}, which also moves)" for a, b in plan.moves for o in olds
                      if fold(b).startswith(fold(o) + "/") or fold(b) == fold(o) and (o != a or b == a)})   # Docs -> docs only changes capitals
    into_self = sorted({b for a, b in plan.moves if fold(b).startswith(fold(a) + "/")})
    if not (missing or taken or twice or same_new or nested or chained or into_self):
        print(f"plan: {len(plan.moves)} moves, no conflicts")
    else:
        print(f"plan: {len(plan.moves)} moves | old missing {len(missing)} | new already taken {len(taken)} | listed twice {len(twice)}"
              f" | inside another moved folder {len(nested)} | lands in a moved place {len(chained)} | into itself {len(into_self)}"
              f" | same destination twice {len(same_new)}")
        for x in (missing + taken + twice + same_new + nested + chained + into_self)[:20]:
            print("   ", x)
        sys.exit("[stop] fix the plan first. Moves that build on each other (a folder and its contents, A->B then B->C) go in separate runs.")
    digits = [a for a in olds if "/" not in a and a.isdigit()]
    if digits:
        print(f"note: one-part number names ({', '.join(digits)}) look like dates and values; they are counted as look-alikes, not rewritten.")


def make_rewriter(plan):
    """Returns rewrite(text, path, origin=None) -> (text, places, look-alikes). origin is where the file lived before the move.

    A literal old path counts when it is
      1) root-relative (nothing path-like right before it) and not a link target in a file-relative type,
      2) the tail of an absolute path under the root, of $CLAUDE_PROJECT_DIR/, ${workspaceFolder}/ or ~/..., or
      3) after a leading / or !/ in .gitignore.
    In file-relative types (markdown, html, js, css) every ./ ../ path and link target is resolved from where the file
    lived and rewritten to point at where its target lives now, so links inside moved files are repaired too.
    In config files (json, yaml, toml, ini, Dockerfile) only ./ and ../ paths are resolved that way.
    Python and shell paths are relative to the working folder, not the file, so they are not resolved.
    A one-part name ("menu") counts only when a path separator follows it; numbers ("2024") never do.
    Anything else (other/data/x.csv, rawdata/x.csv, x.csv.bak, "menu" alone) is a look-alike and stays."""
    table = {}
    for old, new in plan.moves:
        for form in {old, unicodedata.normalize("NFC", old), unicodedata.normalize("NFD", old)}:
            for sep in ("/", "\\", "\\\\"):   # a one-part name is the same in every form: the "/" form is kept
                table.setdefault(form.replace("/", sep), (old, new, sep))
    if not table:
        return lambda text, path, origin=None: (text, 0, 0)
    pat = re.compile("(" + trie_regex(list(table)) + r")(?![A-Za-z0-9_\-]|\.\w)")
    r = plan.root
    roots = {r.replace("\\", "/") + "/", r.replace("/", "\\") + "\\", r.replace("\\", "\\\\") + "\\\\"}
    for v in ("$claude_project_dir", "${claude_project_dir}", "\"$claude_project_dir\"", "\"${claude_project_dir}\"", "%claude_project_dir%", "${workspacefolder}"):
        roots |= {f + s for f in (v, v.replace('"', '\\"')) for s in ("/", "\\", "\\\\")}   # \"...\" is how JSON writes the quoted form
    home = os.path.expanduser("~")
    if os.path.normcase(r).startswith(os.path.normcase(home) + os.sep):
        roots.add("~/" + os.path.relpath(r, home).replace("\\", "/") + "/")
    roots = {x.lower() for x in roots}
    width = max(map(len, roots)) + 2
    moved_to = {os.path.normcase(os.path.normpath(plan.at(o))): os.path.normpath(plan.at(n)) for o, n in plan.moves}
    top = os.path.normcase(os.path.normpath(plan.root))
    landing = [os.path.normcase(os.path.normpath(plan.at(n))) for _, n in plan.moves]
    lands = lambda p: any(c == x or c.startswith(x + os.sep) or x.startswith(c + os.sep) for c in [os.path.normcase(p)] for x in landing)   # made by the plan: the same before the move as after it
    listed = {}

    def longer_on_disk(old, nx):
        """True when a file or folder named old + nx... (assets/bgm素材) sits beside old: nx starts a longer name, not a word ending."""
        d = os.path.dirname(plan.at(old))
        if d not in listed:
            try:
                listed[d] = [fold(unicodedata.normalize("NFC", x)) for x in os.listdir(d)]
            except OSError:
                listed[d] = []
        return any(x.startswith(fold(unicodedata.normalize("NFC", os.path.basename(old) + nx))) for x in listed[d])

    def now_at(p):
        """Where an absolute path lives after the moves (itself or a parent folder moved), or None."""
        p = os.path.normpath(p); cur = os.path.normcase(p)
        while cur.startswith(top) and len(cur) >= len(top):
            if cur in moved_to:
                return os.path.normpath(moved_to[cur] + p[len(cur):])
            up = os.path.dirname(cur)
            if up == cur:
                break
            cur = up
        return None

    def rel_token(target, here, like):
        t = os.path.relpath(target, here).replace(os.sep, "/")
        if like.startswith("./") and not t.startswith(".."):
            t = "./" + t
        return t.replace("/", "\\") if "\\" in like and "/" not in like else t

    def escaped(old, new, after):
        """"data\\n" in a string is a word and a newline: a backslash and an escape letter is a path only when that entry exists."""
        e = ESCAPE.match(after)
        return bool(e) and not any(os.path.exists(os.path.join(plan.at(x), e.group(1))) for x in (old, new))

    def rewrite(text, path, origin=None):
        here = os.path.dirname(path); base = os.path.dirname(origin) if origin else here
        low = path.lower(); name = os.path.basename(low)
        away = not under(plan.root, path)   # an "outside" file: a bare relative path there may belong to another project
        file_rel = low.endswith(FILE_RELATIVE)
        dot_rel = low.endswith(DOT_RELATIVE) or name in DOT_RELATIVE_NAMES or name.startswith("dockerfile.")
        gitignore = name == ".gitignore"
        own_below = bool(OWN_DOT.match(name)) and not away and os.path.normcase(here) != os.path.normcase(plan.root)
        out, last, n, alike = [], 0, 0, 0
        for m in pat.finditer(text):
            s = m.start()
            nx = text[m.end():m.end() + 1]
            ending = m.group(1)[-1].isascii() and CJK.match(nx) and not longer_on_disk(table[m.group(1)][0], nx)
            if s and (text[s - 1].isalnum() or text[s - 1] in "_.-%@~$:") or nx.isalnum() and not ending:
                alike += 1   # @types/, ~assets/, host:data/ name something else; 메뉴판 and bgm素材 (on disk) are longer names, but 에 after data/raw is a Korean ending
                continue
            old, new, sep = table[m.group(1)]
            rooted = s and text[s - 1] in "/\\" and (any(text[max(0, s - width):s].lower().endswith(f) for f in roots)
                                                     or (gitignore and re.search(r"(?:^|\n)!?/$", text[max(0, s - 3):s])))
            if own_below and not rooted:   # "main": "lib/index.js" in packages/foo/package.json is foo's lib, built or not
                alike += 1
                continue
            if "/" not in old:   # one-part name: a path only after the root or when a separator follows; numbers only after the root
                nxt = text[m.end():m.end() + 2]
                if not rooted and (old.isdigit() or nxt[:1] not in ("/", "\\") or escaped(old, new, text[m.end():])):
                    alike += 1
                    continue
                sep = "\\\\" if nxt == "\\\\" or text[s - 2:s] == "\\\\" else ("\\" if "\\" in (nxt[:1], text[s - 1:s]) else "/")
            if s and text[s - 1] in "/\\":
                if not rooted:
                    k = s
                    while k and text[k - 1] not in STOP:
                        k -= 1
                    dot = text[k:s] in ("./", ".\\", ".\\\\")   # "./data/x" or ".\data\x" in a script is data/x,
                    q = os.path.join(base, *old.split("/"))   # unless that name sits next to the file below the root:
                    near = dot and os.path.normcase(base) != os.path.normcase(plan.root) and (os.path.exists(q) and not lands(q) or bool(now_at(q)))   # judged as before the move, so the dry run and --apply agree
                    if near and not (file_rel or dot_rel or away):   # then it follows that neighbour (moved or not) from where the file lands
                        t = rel_token(now_at(q) or q, here, "./").replace("/", text[k + 1:s])
                        if t == text[k:m.end()]:
                            alike += 1
                        else:
                            out.append(text[last:k]); out.append(t); last = m.end(); n += 1
                        continue
                    if not (dot and not (file_rel or dot_rel or away or near)):
                        if not ((file_rel or dot_rel) and text[k:s].startswith(".")):   # ./ and ../ are handled below
                            alike += 1
                        continue
            elif away:   # outside the root only rooted forms ($CLAUDE_PROJECT_DIR/, ~/..., the absolute root) name this project
                alike += 1
                continue
            elif file_rel and LINK_CTX.search(text[max(0, s - 12):s]):
                continue   # a link target is relative to the file: rewrite_relative decides
            out.append(text[last:s]); out.append(new.replace("/", sep)); last = m.end(); n += 1
        out.append(text[last:])
        text = "".join(out)
        if file_rel or dot_rel:
            text, k = rewrite_relative(text, here, base, origin is not None, links=file_rel, own=bool(OWN_DOT.match(name)), away=away)
            n += k
        if low.endswith(".py") and not away:   # ROOT / "data" outside the root may be another project's ROOT
            text, k = rewrite_joined(text)
            n += k
        return text, n, alike

    def rewrite_relative(text, here, base, moved_self, links, own=False, away=False):
        n = 0

        def fix(m):
            nonlocal n
            g = next((i for i in (1, 2, 3) if m.group(i)), 0)
            tok = m.group(g) if g and (g < 3 or links) else None
            if not tok:
                return m.group(0)
            cut = min([i for i in (tok.find("#"), tok.find("?")) if i > 0] or [len(tok)])
            body, tail = tok[:cut], tok[cut:]
            plain = unquote(body).replace("\\", "/")
            dest, rel_from = None, here
            # config files: ./ is the file's folder for tsconfig, the repository root for CI files and many Dockerfiles.
            # The root is tried only when nothing by that name sits, or will sit, next to the file, and never for
            # package.json, tsconfig or compose files (packages/foo/lib is its own lib, even before a build makes it).
            mine = os.path.normpath(os.path.join(base, plain))
            near = os.path.exists(mine) or any(os.path.exists(mine + e.replace("/", os.sep)) for e in JS_TRY) or lands(mine)
            for b, h in ((base, here),) + (((plan.root, plan.root),) if not links and not near and not own and not away and os.path.normcase(base) != os.path.normcase(plan.root) else ()):
                target = os.path.normpath(os.path.join(b, plain))
                dest = now_at(target)
                if dest is None:
                    for e in JS_TRY:
                        d = now_at(target + e.replace("/", os.sep))
                        if d and d.endswith(e.replace("/", os.sep)):
                            dest = d[:-len(e)]; break
                if dest is not None:
                    rel_from = h
                    break
            if dest is None:
                if not moved_self or not near:
                    return m.group(0)
                dest = mine
            new_body = rel_token(dest, rel_from, body)
            if body[-1:] in "/\\" and new_body[-1:] not in "/\\":
                new_body += body[-1]
            if "%" in body:
                new_body = quote(new_body, safe="/\\._-~")
            if new_body == body:
                return m.group(0)
            n += 1
            return m.group(0)[:m.start(g) - m.start(0)] + new_body + tail + m.group(0)[m.end(g) - m.start(0):]
        return REL_TOKEN.sub(fix, text), n

    old_to_new = dict(plan.moves)
    seg = r"""(?:"[^"\n{}\\]+"|'[^'\n{}\\]+')"""
    # {1,40}: a list of strings that never closes with ) would make an open-ended chain retry from every item (n squared)
    chains = [re.compile(r"((?:\s*/\s*" + seg + r")+)"), re.compile(r"((?:\s*,\s*" + seg + r"){1,40})\s*\)")]

    def rewrite_joined(text):
        """ROOT / "data" / "shops" / "x.csv" and os.path.join(ROOT, "data", "shops"): pieces that start at a plain name
        and together spell an old path are rebuilt from the new path, in the same quote style.
        Chains that start at a call (Path.home() / "data") and commas outside os.path.join/joinpath/Path are left alone."""
        n = 0
        rootish = {v for v in re.findall(r"(?m)^\s*([A-Za-z_]\w*)\s*=.*__file__", text)}   # names this file builds from __file__

        def is_root(name):
            return name in rootish or re.search(r"root|base|project|repo", name, re.I)
        for chain, glue in zip(chains, (" / ", ", ")):
            def fix(m):
                nonlocal n
                left = m.string[max(0, m.start() - 40):m.start()]
                if glue == " / ":
                    w = re.search(r"(?<![.\w])([A-Za-z_]\w*)\s*$", left)
                    if not w or not is_root(w.group(1)):
                        return m.group(0)
                if glue == ", ":
                    open_at = m.string.rfind("(", 0, m.start())
                    w = re.fullmatch(r"\s*([A-Za-z_]\w*)\s*", m.string[open_at + 1:m.start()]) if open_at >= 0 else None
                    if not w or not is_root(w.group(1)) or not re.search(r"(?:join|joinpath|Path|PurePath|PurePosixPath|PureWindowsPath)\s*$", m.string[max(0, open_at - 30):open_at]):
                        return m.group(0)
                pieces = re.findall(seg, m.group(1))
                quote_ch, parts = pieces[0][0], [p[1:-1].strip("/") for p in pieces]
                for i in range(len(parts), 0, -1):
                    old = "/".join(parts[:i])
                    if old in old_to_new and not (i == 1 and old.isdigit()):
                        n += 1
                        lead = re.match(r"\s*[/,]\s*", m.group(1)).group(0)
                        rebuilt = lead + glue.join(quote_ch + x + quote_ch for x in old_to_new[old].split("/") + parts[i:])
                        return rebuilt + m.group(0)[len(m.group(1)):]
                return m.group(0)
            text = chain.sub(fix, text)
        return text, n
    return rewrite


PATHLIB_CLIMB = re.compile(r"(Path\(__file__\)(?:\.resolve\(\)|\.absolute\(\))?)(\.parents\[(\d+)\]|(?:\.parent){2,})")
DIRNAME = re.compile(r"((?:os\.path\.dirname\(\s*){2,})(os\.path\.(?:abspath|realpath)\(\s*__file__\s*\)|__file__)")


def fix_root_math(text, delta, old_file, moved_item):
    """A climb from __file__ that lands outside the moved item (usually the project root) must climb delta more
    after the move. A climb that stays inside the moved item (a package's own folder) moves with it and stays."""
    dirs = old_file.split("/")[:-1]
    n = 0

    def lands_outside(level):   # level 1 = the file's own folder
        keep = len(dirs) - (level - 1)
        if keep < 0:
            return False
        target = "/".join(dirs[:keep])
        return not (target == moved_item or target.startswith(moved_item + "/"))

    def pathlib_form(m):
        nonlocal n
        level = int(m.group(3)) + 1 if m.group(3) is not None else m.group(2).count(".parent")
        if not lands_outside(level) or level + delta < 1:
            return m.group(0)
        n += 1
        return f"{m.group(1)}.parents[{level + delta - 1}]"
    text = PATHLIB_CLIMB.sub(pathlib_form, text)

    out, last = [], 0
    for m in DIRNAME.finditer(text):
        level = m.group(1).count("dirname")
        close = re.match(r"(\s*\)){%d}" % level, text[m.end():])
        if not close or level + delta < 1 or not lands_outside(level):
            continue
        out.append(text[last:m.start()])
        out.append("os.path.dirname(" * (level + delta) + m.group(2) + ")" * (level + delta))
        last = m.end() + close.end(); n += 1
    out.append(text[last:])
    return "".join(out), n


def check(plan, files):
    syntax, missing = [], set()
    tops = tuple(x.strip("/").split("/")[0] for x in plan.prefixes)
    link = re.compile(r"\]\((<[^>]+>|[^)\s]+)")
    for p in files:
        try:
            t = read_text(p)
        except (UnicodeDecodeError, OSError):
            continue
        rel = plan.shown(p)
        if p.endswith(".py"):
            try:
                compile(t.lstrip("\ufeff"), p, "exec")
            except SyntaxError as e:
                syntax.append(f"{rel}: line {e.lineno} {e.msg}")
        for pre in plan.prefixes:
            for m in re.finditer(r"(?<![\w.\-/\\])" + re.escape(pre) + r"[^\"'\s()<>`,;:*\]|{}]+", t):
                end = re.match(r".*?\." + EXT + r"(?:\.[A-Za-z0-9]+)*(?![A-Za-z0-9])", m.group(0))   # keep x.csv.bak whole
                q = end.group(0) if end else m.group(0).rstrip(".")
                if "{" not in q and "." in os.path.basename(q) and not os.path.exists(plan.at(q)):
                    missing.add(f"{rel}: {q}")
            for m in re.finditer(r"(?<![\w.\-/\\])\.[/\\]{1,2}(" + re.escape(pre).replace("/", r"[/\\]{1,2}") + r"[^\"'\s()<>`,;:*\]|{}]+)", t):
                q = re.sub(r"[/\\]+", "/", m.group(1))   # ./data/x or .\data\x: the working folder (the root) or the file's own folder
                end = re.match(r".*?\." + EXT + r"(?:\.[A-Za-z0-9]+)*(?![A-Za-z0-9])", q)
                q = end.group(0) if end else q.rstrip("./")
                if "{" not in q and "." in os.path.basename(q) and not any(os.path.exists(os.path.join(d, *q.split("/"))) for d in (plan.root, os.path.dirname(p))):
                    missing.add(f"{rel}: {q}")
        if p.lower().endswith((".md", ".markdown", ".mdx")):
            prose = re.sub(r"(?s)```.*?```|`[^`\n]*`", "", t)   # a link shown as an example inside code is not a link
            for m in link.finditer(prose):
                q = m.group(1).strip("<>")
                q = unquote(re.split(r"[#?]", q)[0])
                if not q or re.match(r"[a-zA-Z][\w+.-]*:", q) or q.startswith("/"):
                    continue
                if not os.path.exists(os.path.normpath(os.path.join(os.path.dirname(p), q))):
                    missing.add(f"{rel}: (link) {m.group(1)}")
        elif p.lower().endswith(FILE_RELATIVE):   # html, js, css: src=, href=, url(), import and require of ./ and ../
            for m in WEB_LINK.finditer(t):
                q = unquote(re.split(r"[#?]", next(g for g in m.groups() if g))[0])
                if not q or re.match(r"[a-zA-Z][\w+.-]*:", q) or q.startswith(("/", "#", "@", "~")) or any(c in q for c in "{}$<>"):
                    continue   # a site address, a page anchor or a template slot, not a file next to this one
                at = os.path.normpath(os.path.join(os.path.dirname(p), q))
                stem, ext = os.path.splitext(at)
                ts = ext in (".js", ".mjs", ".cjs", ".jsx") and any(os.path.exists(stem + s) for s in (".ts", ".tsx", ".mts", ".cts"))
                if not (os.path.exists(at) or ts or any(os.path.exists(at + s) for s in JS_TRY)):   # TypeScript imports x.ts as "./x.js"
                    missing.add(f"{rel}: (link) {q}")
        if p.endswith(".py"):
            for m in re.finditer(r'((?:__file__\)(?:\.resolve\(\))?\.parent)|\w+)((?:\s*/\s*["\'][^"\'\n{}]+["\'])+)', t):
                parts = re.findall(r'["\']([^"\'\n{}]+)["\']', m.group(2))
                if m.group(1).startswith("__file__"):
                    q = os.path.join(os.path.dirname(p), *parts)
                elif parts and parts[0].split("/")[0] in tops:
                    q = os.path.join(plan.root, *parts)
                else:
                    continue
                if "*" in q:
                    if not glob.glob(q):
                        missing.add(f"{rel}: (glob matches 0) {' / '.join(parts)}")
                elif "." in os.path.basename(q) and not os.path.exists(q):
                    missing.add(f"{rel}: (joined) {' / '.join(parts)}")
    print(f"check: syntax errors {len(syntax)} | missing paths {len(missing)}")
    for x in syntax + sorted(missing)[:40]:
        print("   ", x)
    if missing:
        print("Give every missing path a reason: not built yet, date in the name, archived on purpose, or really broken.")
    return syntax, sorted(missing)


def move_all(plan, forget=()):
    """Move everything, or nothing: if one move fails, the ones already done are moved back, and only then are forget's files removed."""
    done = []
    for a, b in plan.moves:
        src, dst = plan.at(a), plan.at(b)
        try:
            if not (inside_root(plan, a) and inside_root(plan, b)):   # checked again right before the move: a folder may have changed since
                raise OSError("a path now leads outside the root")
            os.makedirs(os.path.dirname(dst) or ".", exist_ok=True)
            if os.path.lexists(dst) and not (fold(a) == fold(b) and os.path.samefile(src, dst)):   # on macOS and Linux a rename would overwrite it without a word
                raise FileExistsError(f"{b} is already there")
            if os.path.normcase(src) == os.path.normcase(dst):   # case-only rename on Windows
                tmp = dst + ".tidy-tmp"; os.rename(src, tmp); os.rename(tmp, dst)
            else:
                os.rename(src, dst) if os.path.splitdrive(src)[0] == os.path.splitdrive(dst)[0] else shutil.move(src, dst)
            done.append((src, dst))
        except OSError as e:
            back = []
            for s, d in reversed(done):
                try:
                    os.rename(d, s)
                except OSError as e2:
                    back.append(f"{d} -> {s} ({e2})")
            note = "Moved back what was already moved." if not back else ("Could not move back: " + "; ".join(back) + "."
                                                                           + (" The undo plan stays in the log folder: take out the moves that did not happen, then run it with --apply." if forget else ""))
            for f in () if back else forget:   # nothing moved: the plan copies would read as a move that happened
                try:
                    os.remove(f)
                except OSError:
                    pass
            sys.exit(f"[stop] move failed: {a} ({e}). {note} No text was rewritten.")


def main(argv):
    if len(argv) < 2 or argv[1] in ("-h", "--help"):
        sys.exit(__doc__)
    plan = Plan(argv[1])
    if "--check" in argv:
        files, _ = plan.text_files()
        syntax, missing = check(plan, files)
        return 1 if syntax or missing else 0
    check_table(plan)
    rewrite = make_rewriter(plan)
    files, skipped = plan.text_files()
    n_files = n_hits = n_alike = 0
    loose = [a for a, _ in plan.moves if "/" not in a and not a.isdigit() and os.path.isfile(plan.at(a))]   # files at the top of the root
    loose_rx = re.compile(r"(?<![\w./\\-])(?:" + "|".join(map(re.escape, loose)) + r")(?![\w/\\-]|\.\w)") if loose else None
    bare, shown = [], []
    going = {}   # a file that will move: count its own relative links from where it will land, as --apply does
    for a, b in plan.moves:
        src, dst = os.path.normpath(plan.at(a)), os.path.normpath(plan.at(b))
        for d, _, fs in ([(os.path.dirname(src), None, [os.path.basename(src)])] if os.path.isfile(src) or is_link(src) else os.walk(src)):
            for f in fs:
                p = os.path.normpath(os.path.join(d, f))
                going[os.path.normcase(p)] = dst + p[len(src):]
    for p in files:
        try:
            text = read_text(p)
        except UnicodeDecodeError:
            skipped.append((p, "not UTF-8, not searched"))
            continue
        except OSError:
            skipped.append((p, "could not be read, not searched"))
            continue
        to = going.get(os.path.normcase(os.path.normpath(p)))
        after, n, a = rewrite(text, to, p) if to else rewrite(text, p)
        n_files += bool(n); n_hits += n; n_alike += a
        if n:   # the changed lines, so a name rewritten by mistake shows before --apply
            shown.append((plan.shown(p), n, [(i + 1, y) for i, (x, y) in enumerate(zip(text.splitlines(), after.splitlines())) if x != y][:3]))
        if loose_rx:
            linked = p.lower().endswith(FILE_RELATIVE)
            k = sum(1 for m in loose_rx.finditer(text) if not (linked and LINK_CTX.search(text[max(0, m.start() - 12):m.start()])))
            if k:
                bare.append((plan.shown(p), k))
    print(f"path strings: {n_hits} in {n_files} files | look-alikes left alone {n_alike}")
    for q, k, lines in shown[:40]:
        print(f"   {k:4} {q}")
        for i, y in lines:
            print(f"      line {i}: {'(hidden: looks like a key)' if tree_view.SECRET_LINE.search(y) else y.strip()[:100]}")
    if len(shown) > 40:
        print(f"   and {len(shown) - 40} more files")
    if bare:   # open("seed.json") could mean any folder, so it is never rewritten. A person has to look
        print(f"bare names left alone: {sum(k for _, k in bare)} in {len(bare)} files. A file moved from the top of the root"
              f" ({', '.join(loose[:5])}) is mentioned there without a folder. Fix these by hand:")
        for q, k in bare[:20]:
            print(f"    {q}: {k}")
    if skipped:
        kinds = collections.Counter(why for _, why in skipped)
        print("skipped: " + " | ".join(f"{why} {k}" for why, k in kinds.items()) + "  (fix these by hand)")
        for p, why in skipped[:20]:
            print(f"   {why}: {p}")
    names_out, crowded = {x.strip("/") for x in plan.exclude if "/" not in x.strip("/")}, int(plan.cfg.get("crowded", 40))
    if "--apply" not in argv:
        direct, _ = tree_view.scan(plan.root, names_out)
        future, carried = dict(direct), {}
        for a, b in plan.moves:   # where the files will sit after the plan, folder by folder
            if os.path.isdir(plan.at(a)):
                for k in [k for k in future if k == a or k.startswith(a + "/")]:
                    n = future.pop(k); future[b + k[len(a):]] = future.get(b + k[len(a):], 0) + n
                    carried[b + k[len(a):]] = carried.get(b + k[len(a):], 0) + n   # a renamed folder is not a new pile
            else:
                pa, pb = (a.rsplit("/", 1)[0] if "/" in a else ""), (b.rsplit("/", 1)[0] if "/" in b else "")
                future[pa] = future.get(pa, 0) - 1; future[pb] = future.get(pb, 0) + 1
        piles = sorted(((f, n) for f, n in future.items() if n > crowded and n > max(direct.get(f, 0), carried.get(f, 0))), key=lambda x: -x[1])
        if piles:
            print(f"[warning] after this plan {len(piles)} folders would hold more than {crowded} files directly inside, more than now: "
                  + ", ".join(f"{f or '(root)'}/ {direct.get(f, 0)}->{n}" for f, n in piles[:6])
                  + ". Put the files into the subfolders where they belong, or set \"crowded\" in the plan if this is intended.")
        print("dry run only. Add --apply to move.")
        return 0

    depth = int(plan.cfg.get("tree_depth", 2))
    before_tree = tree_view.scan(plan.root, names_out)   # the whole project before anything moves
    where = name = None
    if plan.log_dir:   # the plan and the undo plan go to disk before anything moves: if that fails, nothing has moved
        try:
            where = plan.at(plan.log_dir); os.makedirs(where, exist_ok=True)
            title = re.sub(r'[\\/:*?"<>|~\s\x00-\x1f]+', "-", plan.cfg.get("title", "tidy-moves")).strip("-")[:60] or "tidy-moves"
            name = time.strftime("%Y%m%d_%H%M%S") + "_" + title; k = 2
            while os.path.exists(os.path.join(where, name + ".md")) or os.path.exists(os.path.join(where, name + ".json")):
                name = f"{name.rsplit('~', 1)[0]}~{k}"; k += 1
            here_root = os.path.relpath(plan.root, where).replace("\\", "/")   # logs never hold the absolute path (it names the user)
            kept = dict(plan.cfg, root=here_root)
            if kept.get("outside"):
                kept["outside"] = [plan.shown(os.path.expanduser(g)) for g in kept["outside"]]
            undo = dict(kept, moves=[[b, a, "undo"] for a, b in reversed(plan.moves)], title=plan.cfg.get("title", "") + "-undo")
            for suffix, data in ((".json", kept), (".undo.json", undo)):
                with open(os.path.join(where, name + suffix), "w", encoding="utf-8") as f:
                    json.dump(data, f, ensure_ascii=False, indent=1)
        except (OSError, ValueError) as e:
            sys.exit(f"[stop] could not write the undo plan into {plan.log_dir} ({e}). Nothing was moved.")
    move_all(plan, [os.path.join(where, name + s) for s in (".json", ".undo.json")] if where else ())
    unwritten, unread = [], []

    def save(q, text):
        try:
            write_text(q, text)
            return True
        except OSError as e:
            unwritten.append(f"{plan.shown(q)} ({e.strerror or e})")
            return False
    origin = {}   # where each moved file lived: its own relative links and __file__ climbs are judged from there
    for a, b in plan.moves:
        src, dst = os.path.normpath(plan.at(a)), os.path.normpath(plan.at(b))
        if os.path.isfile(dst) or is_link(dst):   # a moved link is moved, never walked into
            origin[os.path.normcase(dst)] = (src, a, a, dst)
        else:
            for d, ds, fs in os.walk(dst):
                ds[:] = [x for x in ds if not is_link(os.path.join(d, x))]   # a junction inside is moved with its folder, never entered
                for f in fs:
                    p = os.path.normpath(os.path.join(d, f)); r = a + p[len(dst):].replace("\\", "/")
                    origin[os.path.normcase(p)] = (src + p[len(dst):], r, a, p)
    fixed_roots, changed = [], []
    real_root = os.path.realpath(plan.root)
    if plan.cfg.get("fix_file_roots"):
        for _, old_file, item, p in origin.values():
            if (not p.lower().endswith(".py") or is_link(p) or not under(real_root, os.path.realpath(p))
                    or plan.skipped_by_rule(p) or os.path.getsize(p) > TEXT_LIMIT):
                continue   # a link is never followed: the file it points at may belong to another project
            b = dict(plan.moves)[item]
            delta = b.count("/") - item.count("/")
            if not delta:
                continue
            try:
                t, k = fix_root_math(read_text(p), delta, old_file, item)
            except (UnicodeDecodeError, OSError):
                unread.append(f"{plan.shown(p)} (not UTF-8 or could not be read)")
                continue
            if k and save(p, t):
                fixed_roots.append((plan.rel(p), k))
    files, _ = plan.text_files()
    for p in files:
        try:
            t = read_text(p)
        except (UnicodeDecodeError, OSError):
            unread.append(f"{plan.shown(p)} (not UTF-8 or could not be read)")
            continue
        o = origin.get(os.path.normcase(os.path.normpath(p)))
        new, n, _ = rewrite(t, p, o[0] if o else None)
        if n and save(p, new):
            changed.append((plan.shown(p), n))
    if unwritten:
        print(f"[warning] could not write {len(unwritten)} files (locked or read-only). They still hold old paths:")
        for x in unwritten[:20]:
            print("   ", x)
    if unread:
        print(f"[warning] could not read {len(unread)} files (not UTF-8 or locked). They may still hold old paths:")
        for x in unread[:20]:
            print("   ", x)
    syntax, missing = check(plan, files)

    after_tree = tree_view.scan(plan.root, names_out)
    piles_before, vague_before = tree_view.warnings(*before_tree, crowded)
    piles_after, vague_after = tree_view.warnings(*after_tree, crowded)
    was = dict(before_tree[0])
    for a, b in plan.moves:   # a folder moved whole keeps its own count: renaming it is not a new pile
        for k in [k for k in before_tree[0] if k == a or k.startswith(a + "/")]:
            was[b + k[len(a):]] = max(was.get(b + k[len(a):], 0), before_tree[0][k])
    new_piles = [(f, n) for f, n in piles_after if n > was.get(f, 0)]
    print(f"tree: folders with more than {crowded} files directly inside {len(piles_before)} -> {len(piles_after)}"
          f" | folders whose name says nothing {len(vague_before)} -> {len(vague_after)}")
    if new_piles:   # the plan dropped files into one flat folder: put them into the subfolders where they belong
        print(f"[warning] this plan piled files directly into {len(new_piles)} folders: "
              + ", ".join(f"{f or '(root)'}/ {was.get(f, 0)}->{n}" for f, n in new_piles[:6]))
    tree_text = ["## Before and after", "", "Before:", "", "```"] + tree_view.render(plan.root, *before_tree, depth, crowded) + ["```", "", "After:", "", "```"] \
        + tree_view.render(plan.root, *after_tree, depth, crowded, compare=before_tree) + ["```"]
    if new_piles:
        tree_text += ["", f"**Piled up by this plan** (more than {crowded} files directly inside, more than before):", ""] \
            + [f"- `{f or '.'}/`: {was.get(f, 0)} -> {n}" for f, n in new_piles]

    if where:
        lines = [f"# Move log: {plan.cfg.get('title', '')}", "",
                 f"- When: {time.strftime('%Y-%m-%d %H:%M:%S')}",
                 f"- What: {len(plan.moves)} moves | texts rewritten {len(changed)} ({sum(n for _, n in changed)} places) | root math fixed in {len(fixed_roots)} files",
                 f"- Check: syntax errors {len(syntax)} | missing paths {len(missing)}",
                 f"- Undo: `python move_paths.py {name}.undo.json --apply` (moves everything back and rewrites the paths again).", ""]
        lines += tree_text + ["", "## From where to where, and why", "", "| old | new | reason |", "|---|---|---|"]
        lines += [f"| `{a}` | `{b}` | {plan.reasons.get(a, '')} |" for a, b in plan.moves]
        lines += ["", "## Texts that call the moved paths", "", "| file | places |", "|---|---|"]
        lines += [f"| `{p}` | {n} |" for p, n in changed]
        if fixed_roots:
            lines += ["", "## Root math fixed (__file__ climbs)", ""] + [f"- `{p}`: {k}" for p, k in fixed_roots]
        if syntax or missing:
            lines += ["", "## Caught by the check (give each a reason)", ""] + [f"- {x}" for x in syntax + missing]
        if unwritten:
            lines += ["", "## Could not be written (still hold old paths)", ""] + [f"- {x}" for x in unwritten]
        if unread:
            lines += ["", "## Could not be read (may still hold old paths)", ""] + [f"- {x}" for x in unread]
        if bare:
            lines += ["", "## Bare names left alone (fix by hand; paths as they were before the move)", ""] + [f"- `{q}`: {k}" for q, k in bare]
        write_text(os.path.join(where, name + ".md"), lang.text("\n".join(lines) + "\n"))
        print(f"log -> {plan.rel(os.path.join(where, name + '.md'))}")
        page = os.path.join(where, name + ".html")   # the same run as a page: folders before and after, with file names
        result_page.write(plan.root, os.path.join(where, name + ".json"), page, title=plan.cfg.get("title") or os.path.basename(plan.root),
                          exclude=plan.exclude, rewritten=dict(changed), broken=len(missing), applied=True)
        print(f"page -> {plan.rel(page)}")
    return 1 if syntax or missing or unwritten or unread else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    import lang; lang.install()   # --lang ko | en
    sys.exit(main(sys.argv))

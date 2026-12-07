"""Affinity score: for every file, which folder does it belong to? Lists the files that sit in the wrong
place as candidates a person can pick from, each with a destination, a confidence tier and a one-line reason.

Usage:
  python affinity.py <root> [--depth 1] [--threshold 0.10] [--top 15] [--loose] [--exclude NAME ...]
                     [--candidates candidates.json]
  python affinity.py --to-plan candidates.json --tiers strong[,likely] [--ids 12,15] --out plan.json

A "place" is a folder `--depth` levels under <root> (depth 2: src/orders, data/orders), or a shallower folder
that holds files directly (misc/). Folders whose name says nothing (misc, temp, new folder) are never
destinations; their files are always candidates. Loose files at the top of <root> (README, LICENSE) are
left alone unless --loose is given.

  affinity = 0.5 x links + 0.5 x text similarity      (text similarity alone when a file names no other file)
  links            share of the files it names, or that name it, which BELONG in the place. A neighbour that
                   itself sits in the wrong folder votes for where its words say it belongs, not where it sits,
                   so one misplaced file cannot drag its neighbours along. A neighbour of another kind
                   (a doc that mentions a script) has no vote on where the script lives.
  text similarity  TF-IDF cosine between the file (name + first lines) and the place (folder name + README +
                   the other files in it, never the file itself). snake_case and camelCase are split;
                   Korean, Chinese and Japanese text is cut into two-letter pieces.

Tiers:
  strong   the files it names and its own words point at the same place
  likely   one kind of evidence points there and the other does not disagree
  unsure   the evidence disagrees, or no subfolder there clearly fits: shown, never moved by default

A destination is a real subfolder: next to the files it names, else the subfolder whose name matches its words.
A place never receives a file type it does not already hold (no .csv into a folder of code).
"""
import json, keyword, math, os, re, sys
from pathlib import Path
from collections import Counter, defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from tree_view import SKIP, VAGUE, in_archive, values_after

TEXT = (".py", ".md", ".txt", ".json", ".jsonl", ".csv", ".html", ".js", ".ts", ".tsx", ".jsx", ".ps1", ".sh", ".yml", ".yaml", ".toml")
CJK = re.compile(r"[぀-ヿ㐀-鿿가-힣]+")
WORD = re.compile(r"[\w.\-]+")
# Words every code file has. They say nothing about which folder a file belongs to.
BOILERPLATE = {w.lower() for w in keyword.kwlist} | set(
    "self cls none true false str int float bool list dict set tuple len range print open path pathlib root parent parents resolve "
    "dirname abspath os sys json re args kwargs main "
    "function const let var export default require module this null undefined interface public private static void".split())


HUB_FILES, HUB_PLACES = 8, 4   # a file that names this many files in this many places is an index, not a neighbour


def head(p, n=200_000):
    if not p.endswith(TEXT):
        return ""
    try:
        with open(p, encoding="utf-8", errors="ignore") as f:
            return f.read(n)
    except OSError:
        return ""


def tokens(s):
    s = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", s)
    out = []
    for w in re.split(r"[^0-9A-Za-z぀-ヿ㐀-鿿가-힣]+", s.lower()):
        if not w:
            continue
        if CJK.fullmatch(w) and len(w) > 2:
            out += [w[i:i + 2] for i in range(len(w) - 1)]
        elif len(w) > 1 and w not in BOILERPLATE:
            out.append(w)
    return out


def analyse(root, depth=1, threshold=0.10, loose=False, exclude=()):
    place_of = {}   # file (path from root) -> its place
    for here, dirs, names in os.walk(root):
        dirs[:] = [x for x in dirs if x not in SKIP and x not in exclude and not x.startswith(".") and not in_archive(x)]
        rel = os.path.relpath(here, root).replace("\\", "/")
        rel = "" if rel == "." else rel
        if not rel and not loose:
            continue
        for n in names:
            if n.lower() == "readme.md" or n.startswith("."):
                continue
            parts = (rel + "/" + n if rel else n).split("/")
            place_of["/".join(parts)] = "/".join(parts[:depth]) if len(parts) > depth else ("/".join(parts[:-1]) or "(top)")
    files = sorted(place_of)
    places = sorted(set(place_of.values()))
    targets = [d for d in places if d != "(top)" and not VAGUE.match(d.rsplit("/", 1)[-1])]
    target_set = set(targets)

    stem = {p: os.path.splitext(os.path.basename(p))[0] for p in files}
    by_stem = defaultdict(list)
    for p, s in stem.items():
        if len(s) >= 3:
            by_stem[s].append(p)
    links = {p: set() for p in files}
    names = {p: set() for p in files}   # the files each file's own text names
    docs = {}
    for a in files:   # one read per file: its words for the link index, its first lines for the text score
        t = head(os.path.join(root, *a.split("/")))
        docs[a] = Counter(tokens(stem[a] + " " + t[:1500]))
        for w in set(WORD.findall(t)):
            for cand in (w, os.path.splitext(w)[0], w.rsplit("/", 1)[-1]):
                for b in by_stem.get(cand, ()):
                    if b != a:
                        links[a].add(b); links[b].add(a); names[a].add(b)
    # an index, a lock file or a move log names files all over the project: its mentions say nothing about where they belong
    # shortcut: the two limits are a judgment call, not measured. Change them if real indexes slip through or real callers are dropped
    hubs = set()   # and its own words resemble every place, so it is no candidate either
    for a, named in names.items():
        if len(named) >= HUB_FILES and len({place_of[b] for b in named}) >= HUB_PLACES:
            hubs.add(a)
            for b in named:
                if a not in names[b]:
                    links[a].discard(b); links[b].discard(a)

    df = Counter(t for d in docs.values() for t in d); N = max(1, len(docs))
    idf = {t: math.log((N + 1) / (c + 1)) for t, c in df.items()}
    w = lambda t: idf.get(t, math.log(N + 1))
    bag = {d: Counter(tokens((d.replace("/", " ").replace("_", " ").replace("-", " ") + " ") * 3
                             + head(os.path.join(root, *d.split("/"), "README.md"), 3000))) for d in targets}
    ext_in = {d: set() for d in targets}
    for p in files:
        d = place_of[p]
        if d in target_set:
            bag[d].update(docs[p]); ext_in[d].add(os.path.splitext(p)[1].lower())
    size = {d: sum(bag[d].values()) for d in targets}
    sq = {d: sum((c * w(t)) ** 2 for t, c in bag[d].items()) for d in targets}
    holders = defaultdict(list)   # extension -> places that already hold it
    for d in targets:
        for e in ext_in[d]:
            holders[e].append(d)

    def text_score(doc, d, own):
        """Cosine between a file and place d, with the file's own words taken out of its own place first.
        Sums run over the file's words only, so big places stay fast."""
        B, S, Q = bag[d], size[d], sq[d]
        if own:
            S -= sum(doc.values())
            Q -= sum(((B[t] * w(t)) ** 2 - ((B[t] - c) * w(t)) ** 2) for t, c in doc.items())
        if S <= 0 or Q <= 1e-12:
            return 0.0
        n = sum(doc.values())
        dot = sum((c / n) * w(t) * ((B[t] - (c if own else 0)) / S) * w(t) for t, c in doc.items())
        na = math.sqrt(sum(((c / n) * w(t)) ** 2 for t, c in doc.items()))
        return dot / (na * math.sqrt(Q) / S) if na else 0.0

    text, belongs = {}, {}   # pass 1: where each file's own words say it belongs
    for p in files:
        now, doc = place_of[p], docs[p]
        allowed = holders.get(os.path.splitext(p)[1].lower(), [])
        T = {d: text_score(doc, d, d == now) for d in allowed} if doc else {}
        if now in target_set and now not in T and doc:
            T[now] = text_score(doc, now, True)
        text[p] = T
        best = max((d for d in T if d in allowed), key=T.get, default=None)
        stay = now in target_set
        belongs[p] = best if best and (not stay or T[best] - T.get(now, 0.0) > threshold) else (now if stay else None)

    rows, cohesion = [], defaultdict(list)
    leaf_load = Counter(p.rsplit("/", 1)[0] if "/" in p else "" for p in files)
    place_size = Counter(place_of.values())
    leaves = defaultdict(set)
    for p in files:
        if place_of[p] in target_set and "/" in p:
            leaves[place_of[p]].add(p.rsplit("/", 1)[0])
    taken = set(files)
    for p in files:   # pass 2: links vote with where the neighbours belong
        now, T = place_of[p], text[p]
        near = [q for q in links[p] if belongs[q] in T]   # a neighbour that belongs where this file type cannot go has no vote
        votes = Counter(belongs[q] for q in near)
        score = {d: round(0.5 * votes[d] / len(near) + 0.5 * t if near else t, 3) for d, t in T.items()}
        now_score = score.get(now, 0.0)
        if now in target_set:
            cohesion[now].append(now_score)
        allowed = [d for d in score if d != now]
        best = max(allowed, key=score.get, default=None)
        if p in hubs and now in target_set:
            continue
        if not best or score[best] - now_score <= threshold:
            if now not in target_set and now != "(top)":   # sits in a folder that is no real home, and nothing resembles it
                rows.append({"file": p, "now": now, "place": None, "to": None, "gap": 0.0, "tier": "unsure", "why": "no place resembles it: you choose"})
            continue
        link_says = votes.most_common(1)[0][0] if votes and votes.most_common(1)[0][1] / len(near) > 0.5 else None
        text_says = belongs[p]
        if link_says == best and text_says == best:
            tier = "strong"
        elif (link_says is None and text_says == best) or (link_says == best and text_says is None):
            tier = "likely"
        else:
            tier = "unsure"
        # a file that is almost alone in its folder has nothing to be compared with: words alone prove little
        lonely = tier == "likely" and link_says is None and now in target_set and place_size[now] <= 2
        if lonely:
            tier = "unsure"
        # top folders usually separate kinds of things (code, tests, data, docs). Words and links cannot judge kind
        leaves_top = depth > 1 and tier != "unsure" and now in target_set and now.split("/")[0] != best.split("/")[0]
        if leaves_top:
            tier = "unsure"
        why = []
        if near:
            why.append(f"{votes[best]} of the {len(near)} files it names belong in {best}" if votes[best] else f"none of the {len(near)} files it names belong in {best}")
        top_words = sorted((t for t in docs[p] if bag[best][t]), key=lambda t: -docs[p][t] * w(t) ** 2 * bag[best][t])[:3]
        why.append(("its words match " + best + ": " + ", ".join(top_words)) if text_says == best and top_words else f"its words point at {text_says or 'no place'}")
        if lonely:
            why.append("its own folder has too few files to compare with")
        if leaves_top:
            why.append(f"it would leave {now.split('/')[0]}/: top folders usually hold different kinds of things")
        # destination: next to the files it names, else the subfolder whose name matches its words
        there = [q.rsplit("/", 1)[0] for q in near if place_of[q] == best and "/" in q]
        home = Counter(there).most_common(1)[0][0] if there else None
        if not home:
            subs = leaves[best] or {best}
            if subs == {best}:
                home = best
            else:
                mine = set(docs[p])
                scored = [(len(mine & set(tokens(s[len(best):]))), s) for s in subs]
                top = max(s for s, _ in scored)
                home = min((s for n, s in scored if n == top), key=lambda s: (leaf_load[s], s)) if top else None
        name = p.rsplit("/", 1)[-1]
        to = f"{home}/{name}" if home else None
        if to is None:
            tier = "unsure"; why.append("no subfolder there clearly fits: you choose")
        elif to in taken:
            tier, to = "unsure", None; why.append("a file with this name is already there")
        else:
            taken.add(to); leaf_load[home] += 1
        rows.append({"file": p, "now": now, "place": best, "to": to, "gap": round(score[best] - now_score, 2), "tier": tier, "why": "; ".join(why)})
    order = {"strong": 0, "likely": 1, "unsure": 2}
    rows.sort(key=lambda r: (order[r["tier"]], -r["gap"], r["file"]))
    for i, r in enumerate(rows, 1):
        r["id"] = i
    return {"places": targets, "files": len(files), "rows": rows,
            "cohesion": {d: round(sum(v) / len(v), 2) for d, v in cohesion.items() if v},
            "counts": {d: len(v) for d, v in cohesion.items()}}


def to_plan(argv):
    opt = lambda k, d=None: argv[argv.index(k) + 1] if k in argv else d
    src, out = opt("--to-plan"), opt("--out", "plan.json")
    data = json.loads(Path(src).read_text(encoding="utf-8-sig"))
    tiers = set((opt("--tiers", "strong")).split(","))
    ids = {int(x) for x in (opt("--ids", "") or "").split(",") if x.strip()}
    picked = [r for r in data["rows"] if r["to"] and (r["tier"] in tiers or r["id"] in ids)]
    root = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(src)), data["root"]))
    plan = {"root": os.path.relpath(root, os.path.dirname(os.path.abspath(out))).replace("\\", "/"),
            "moves": [[r["file"], r["to"], f"{r['tier']}, affinity +{r['gap']}: {r['why']}"] for r in picked],
            "search": ["**/*.py", "**/*.md", "**/*.json", "**/*.txt", "**/*.yml", "**/*.yaml", "**/*.toml", "**/*.html", "**/*.js", "**/*.mjs",
                       "**/*.jsx", "**/*.ts", "**/*.tsx", "**/*.css", "**/*.scss", "**/*.vue", "**/*.svelte", ".claude/**/*.json", ".gitignore",
                       "**/*.sh", "**/*.ps1", "**/*.ipynb", "**/*.ini", "**/*.cfg", "**/Dockerfile*", "**/Makefile", ".github/**/*.yml", ".claude/**/*.py"],
            "check_prefixes": sorted({r["file"].split("/")[0] + "/" for r in picked} | {r["to"].split("/")[0] + "/" for r in picked}),
            "exclude": ["/.git/", "/.claude/worktrees/"],   # a worktree is another branch's copy of the project
            "fix_file_roots": True, "log_dir": "docs/moves", "title": "tidy"}
    with open(out, "w", encoding="utf-8") as f:
        json.dump(plan, f, ensure_ascii=False, indent=1)
    left = Counter(r["tier"] for r in data["rows"] if r not in picked)
    print(f"plan -> {out} | {len(picked)} moves | not in the plan: " + (", ".join(f"{t} {n}" for t, n in left.items()) or "none"))
    print("Next: python move_paths.py " + out + "   (dry run first)")
    return 0


def main(argv):
    if "--to-plan" in argv:
        return to_plan(argv)
    if len(argv) < 2 or argv[1] in ("-h", "--help"):
        sys.exit(__doc__)
    root = os.path.abspath(argv[1])
    opt = lambda k, d: argv[argv.index(k) + 1] if k in argv else d
    depth, threshold, top = int(opt("--depth", "1")), float(opt("--threshold", "0.10")), int(opt("--top", "15"))
    exclude = set(values_after(argv, "--exclude"))
    res = analyse(root, depth, threshold, "--loose" in argv, exclude)
    rows = res["rows"]
    print(f"root {root} | places {len(res['places'])} | files {res['files']} | threshold {threshold}")
    print("\n[cohesion] average score files get from their own place (higher = the place holds one job)")
    for d in res["places"]:
        if d in res["cohesion"]:
            print(f"  {res['cohesion'][d]:.2f}  {d} ({res['counts'][d]} files)")
    n = Counter(r["tier"] for r in rows)
    print(f"\n[candidates] {len(rows)} files look misplaced: strong {n['strong']} | likely {n['likely']} | unsure {n['unsure']}")
    for tier in ("strong", "likely", "unsure"):
        part = [r for r in rows if r["tier"] == tier]
        if part:
            print(f"\n  {tier} ({len(part)}), showing {min(top, len(part))}:")
        for r in part[:top]:
            to = r["to"] or (f"(you choose a folder in {r['place']})" if r["place"] else "(you choose)")
            print(f"  #{r['id']} {r['file']}\n      -> {to}   +{r['gap']}   {r['why']}")
    out = opt("--candidates", None)
    if out:
        data = {"root": os.path.relpath(root, os.path.dirname(os.path.abspath(out))).replace("\\", "/"), "depth": depth, "rows": rows}
        with open(out, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=0)
        print(f"\ncandidates -> {out}\nA person decides. Then: python affinity.py --to-plan {out} --tiers strong --ids <likely rows you accept> --out plan.json")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    import lang; lang.install()   # --lang ko | en
    sys.exit(main(sys.argv))

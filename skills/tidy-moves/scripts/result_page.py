"""A one-file HTML page of a tidy: where the files went, three numbers, and the folders before and after.

Usage:
  python result_page.py <root> --out page.html                     the folder as it is now (one column)
  python result_page.py <root> plan.json --out page.html            a plan not applied yet (before, and after as it would be)
  python result_page.py <root> <log>.json --out page.html           a finished run (move_paths.py --apply also writes this page)
  options: --title NAME  --exclude NAME ...  --lang ko|en

A plan or a run shows a flow chart (each band is one folder-to-folder move, as thick as the files it carries),
the files moved, the paths rewritten and the broken paths, then the two folder trees side by side.
"Changed only" is on when the page opens: the trees show only what moved or was rewritten. Turn it off to see every folder.
A moved file is marked in both columns with where it went or came from; hover or focus it to see the reason.
Standard library only. The page needs no network and opens in any browser.
"""
import html, json, os, re, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lang
from tree_view import SKIP, VAGUE, in_archive, is_link, values_after

PILE, SHOW = 40, 12   # flag a folder with more files than PILE directly inside; show SHOW files before "N more"

WORDS = {
    "en": dict(result="tidy result", plan="tidy plan", folder="folder structure", before="Before", after="After", top="top",
               not_yet="Nothing has moved yet.", only="Changed only",
               moved=lambda p: "files to move" if p else "files moved",
               paths=lambda f, p: f"paths {'to rewrite' if p else 'rewritten'} · in {f:,} files", broken="broken paths",
               flow=lambda a, b, n: f"{a} → {b}: {n:,} file{'s' if n != 1 else ''}", files=lambda n: f"{n:,} file{'s' if n != 1 else ''}",
               now=lambda d, n: f"{d:,} folders, {n:,} files. Click a folder to see the files inside.",
               went=lambda to, p: f"{'to be moved' if p else 'moved'} to {to}", came=lambda fr, p: f"{'will come' if p else 'came'} from {fr}",
               vague="name does not say what is inside", pile=lambda n: f"{n:,} files in one folder", empty="empty",
               inner=lambda n: f"{n} folders inside need a look", fixed=lambda n, p: f"{n} path{'s' if n != 1 else ''} {'to rewrite' if p else 'rewritten'}",
               log="log of this run", more=lambda n: f"{n:,} more"),
    "ko": dict(result="정리 결과", plan="정리 계획", folder="폴더 구조", before="정리 전", after="정리 후", top="맨 위",
               not_yet="아직 아무것도 옮기지 않았습니다.", only="바뀐 것만",
               moved=lambda p: "옮길 파일" if p else "옮긴 파일",
               paths=lambda f, p: f"{'고칠' if p else '고친'} 경로 · 파일 {f:,}개", broken="깨진 경로",
               flow=lambda a, b, n: f"{a} → {b}: {n:,}개", files=lambda n: f"{n:,}개",
               now=lambda d, n: f"폴더 {d:,}개, 파일 {n:,}개입니다. 폴더를 누르면 안에 든 파일이 펼쳐집니다.",
               went=lambda to, p: f"{to} 폴더로 {'옮길 파일' if p else '옮김'}", came=lambda fr, p: f"{fr} 폴더에서 {'올 파일' if p else '옴'}",
               vague="이름만으로는 내용을 알 수 없음", pile=lambda n: f"파일 {n:,}개가 한 폴더에", empty="빈 폴더",
               inner=lambda n: f"안에 손볼 폴더 {n}개", fixed=lambda n, p: f"{'고칠 경로' if p else '고친 경로'} {n}개",
               log="이번 정리 기록", more=lambda n: f"외 {n:,}개"),
}


def walk(root, exclude):
    """Every file under root as a path from the root, skipping tool folders and the exclude list."""
    names = set(SKIP) | {x.strip("/") for x in exclude if "/" not in x.strip("/")}
    paths = [x for x in exclude if "/" in x.strip("/")]
    out = []
    for d, ds, fs in os.walk(root):
        rel = os.path.relpath(d, root).replace("\\", "/")
        ds[:] = sorted(x for x in ds if x not in names and not is_link(os.path.join(d, x))
                       and not any(p in f"/{rel}/{x}/".replace("/./", "/") for p in paths))
        out += [f if rel == "." else f"{rel}/{f}" for f in sorted(fs)]
    return out


def node():
    return {"d": {}, "f": []}


def tree(files):
    t = node()
    for f in files:
        cur = t
        for p in f.split("/")[:-1]:
            cur = cur["d"].setdefault(p, node())
        cur["f"].append(f.split("/")[-1])
    return t


def count(n):
    return len(n["f"]) + sum(count(c) for c in n["d"].values())


def flagged(n, path):
    if in_archive(path):
        return 0
    me = int(bool(VAGUE.match(path.rsplit("/", 1)[-1])) or len(n["f"]) > PILE)
    return me + sum(flagged(c, f"{path}/{k}") for k, c in n["d"].items())


def short(here, there, w):
    """The destination as seen from the file's own folder: a subfolder by its name, anything else by its full path."""
    if not there:
        return w["top"] + "/"
    return (there[len(here) + 1:] if here and there.startswith(here + "/") else there) + "/"


def flows(moves, new_of):
    """One band per folder-to-folder move: a moved folder by its own name, a moved file by the folder it sits in."""
    out = {}
    for a, b, _ in moves:
        inside = [o for o in new_of if o == a or o.startswith(a + "/")]
        if not inside:
            continue
        whole = any(o.startswith(a + "/") for o in inside)
        key = (a, b) if whole else (os.path.dirname(a).replace("\\", "/"), os.path.dirname(b).replace("\\", "/"))
        out[key] = out.get(key, 0) + len(inside)
    return [(a, b, n) for (a, b), n in out.items()]


def flow_svg(bands, w):
    """The flow chart as inline SVG: folders before on the left, after on the right, band width = files moved."""
    E = html.escape
    bands = sorted(bands, key=lambda x: -x[2])
    left = list(dict.fromkeys(a for a, _, _ in bands))
    bands.sort(key=lambda x: (left.index(x[0]), -x[2]))
    right = list(dict.fromkeys(b for _, b, _ in bands))
    total = sum(n for _, _, n in bands)
    W, pad, bar = 960, 14, 1.5
    H = max(340, max(len(left), len(right)) * 54)
    scale = (H - pad * (max(len(left), len(right)) + 1)) / total

    def place(names, key):
        y, out = pad, {}
        for name in names:
            h = max(4, sum(n for *ab, n in bands if ab[key] == name) * scale)
            out[name] = [y, h, 0]
            y += h + pad
        return out, y

    ln, lh = place(left, 0)
    rn, rh = place(right, 1)
    lx, rx = 250, W - 250
    name = lambda p: (w["top"] if not p else p if len(p) <= 30 else "…" + p[-29:]) + "/"
    parts = []
    for a, b, n in bands:
        h = max(3, n * scale)
        y1, y2 = ln[a][0] + ln[a][2] + h / 2, rn[b][0] + rn[b][2] + h / 2
        ln[a][2] += h
        rn[b][2] += h
        mid = (lx + rx) / 2
        parts.append(f'<path class="band" stroke-width="{h:.1f}" d="M{lx + bar},{y1:.1f} C{mid},{y1:.1f} {mid},{y2:.1f} {rx},{y2:.1f}">'
                     f'<title>{E(w["flow"](name(a), name(b), n))}</title></path>')
    for a, (y, h, _) in ln.items():
        parts.append(f'<rect class="node" x="{lx}" y="{y:.1f}" width="{bar}" height="{h:.1f}"/>'
                     f'<text class="lbl s" x="{lx - 12}" y="{y + h / 2 + 4:.1f}" text-anchor="end">{E(name(a))}</text>')
    for b, (y, h, _) in rn.items():
        src = [a for a, bb, _ in bands if bb == b]
        label = "…/" + b[len(src[0]) + 1:] + "/" if len(src) == 1 and src[0] and b.startswith(src[0] + "/") else name(b)
        parts.append(f'<rect class="node" x="{rx}" y="{y:.1f}" width="{bar}" height="{h:.1f}"/>'
                     f'<text class="lbl" x="{rx + 12}" y="{y + h / 2 + 4:.1f}">{E(label)}</text>')
        if h > 22:
            parts.append(f'<text class="cnt" x="{rx + 12}" y="{y + h / 2 + 20:.1f}">{E(w["files"](sum(n for _, bb, n in bands if bb == b)))}</text>')
    said = w["before"] + " → " + w["after"] + ": " + "; ".join(f"{a} → {b} {w['files'](n)}" for a, b, n in bands)   # what a screen reader says
    return f'<svg viewBox="0 0 {W} {max(H, lh, rh):.0f}" role="img" aria-label="{E(said)}">{"".join(parts)}</svg>'


def write(root, log_json, out, title=None, exclude=(), rewritten=None, broken=None, applied=False):
    w = WORDS[lang.CODE]
    E = html.escape
    root = os.path.abspath(root)
    now = walk(root, exclude)
    moves = []
    if log_json:
        with open(log_json, encoding="utf-8-sig") as f:
            moves = json.load(f)["moves"]
    moves = [(m[0].replace("\\", "/").strip("/"), m[1].replace("\\", "/").strip("/"), m[2] if len(m) > 2 else "") for m in moves]
    # after --apply a case-only rename still "exists" on Windows and macOS, so the caller says it ran
    preview = not applied and bool(moves) and all(os.path.exists(os.path.join(root, *a.split("/"))) for a, _, _ in moves)
    new_of, old_of, why = {}, {}, {}
    if preview:   # the files are still in their old places: work out where each would go
        for a, b, r in moves:
            for f in now:
                if f == a or f.startswith(a + "/"):
                    n = b + f[len(a):]
                    new_of[f], old_of[n], why[n] = n, f, r
        before, after = now, sorted(new_of.get(f, f) for f in now)
    else:         # the files have moved: work out where each came from
        for a, b, r in moves:
            for f in now:
                if f == b or f.startswith(b + "/"):
                    o = a + f[len(b):]
                    new_of[o], old_of[f], why[f] = f, o, r
        after = now
    this_log = os.path.splitext(os.path.basename(log_json))[0] if log_json and not preview else None
    logs = {f for f in after if this_log and os.path.basename(f).startswith(this_log)}
    if not preview:
        before = sorted({old_of.get(f, f) for f in after if f not in logs})
    fixed = dict(rewritten or {})
    if preview and not fixed:   # count with move_paths.py's own rules, so the page and the dry run agree
        import types, move_paths
        at = lambda r: os.path.join(root, *r.split("/"))
        rewrite = move_paths.make_rewriter(types.SimpleNamespace(moves=[(a, b) for a, b, _ in moves], root=root, at=at))
        searched = {os.path.relpath(p, root).replace("\\", "/") for p in move_paths.Plan(log_json).text_files()[0]}
        for f in now:
            p = at(f)
            if f in searched:
                with open(p, encoding="utf-8", errors="ignore") as fh:
                    t = fh.read()
                to = new_of.get(f)   # a file that will move counts its links from where it lands, as the dry run does
                _, k, _ = rewrite(t, at(to), p) if to else rewrite(t, p)
                if k:
                    fixed[new_of.get(f, f)] = k

    def badges(name, path, n):
        b = []
        if VAGUE.match(name) and not in_archive(path):
            b.append(f'<span class="tag warn">{E(w["vague"])}</span>')
        if len(n["f"]) > PILE and not in_archive(path):
            b.append(f'<span class="tag warn">{E(w["pile"](len(n["f"])))}</span>')
        if count(n) == 0:
            b.append(f'<span class="tag dim">{E(w["empty"])}</span>')
        inner = sum(flagged(c, f"{path}/{k}") for k, c in n["d"].items())
        if inner:
            b.append(f'<span class="tag warn">{E(w["inner"](inner))}</span>')
        return "".join(b)

    def touched(path, side):
        p = path + "/"
        keys = set(new_of) if side == "before" else set(old_of) | set(fixed) | logs
        return any(k.startswith(p) for k in keys)

    def file_li(path, name, side, hot):
        cls = ' class="hot"' if hot else ""
        if side == "before" and path in new_of:
            to = short(os.path.dirname(path).replace("\\", "/"), os.path.dirname(new_of[path]).replace("\\", "/"), w)
            return (f'<li{cls}><div class="file out" data-pair="{E(new_of[path])}" tabindex="0" title="{E(w["went"](to, preview))}">'
                    f'<span class="nm">{E(name)}</span><span class="note">→ {E(to)}</span></div></li>')
        if side == "after" and path in old_of:
            fr = short(os.path.dirname(path).replace("\\", "/"), os.path.dirname(old_of[path]).replace("\\", "/"), w)
            extra = f'<span class="tag fix">{E(w["fixed"](fixed[path], preview))}</span>' if path in fixed else ""
            reason = f'<span class="why">{E(lang.text(why[path]))}</span>' if why.get(path) else ""
            return (f'<li{cls}><div class="file in" data-pair="{E(path)}" tabindex="0" title="{E(w["came"](fr, preview))}">'
                    f'<span class="nm">{E(name)}</span><span class="note">← {E(fr)}</span>{extra}{reason}</div></li>')
        extra = ""
        if side == "after" and path in fixed:
            extra += f'<span class="tag fix">{E(w["fixed"](fixed[path], preview))}</span>'
        if side == "after" and path in logs:
            extra += f'<span class="tag new">{E(w["log"])}</span>'
        return f'<li{cls}><div class="file"><span class="nm">{E(name)}</span>{extra}</div></li>'

    def render(n, path, side):
        rows = []
        for name in sorted(n["d"], key=str.lower):
            c, p = n["d"][name], f"{path}/{name}" if path else name
            hot = touched(p, side)
            rows.append(f'<li class="dir{" hot" if hot else ""}"><details{" open" if hot else ""}><summary><span class="nm">{E(name)}/</span>'
                        f'<span class="cnt">{count(c):,}</span>{badges(name, p, c)}</summary><ul>{render(c, p, side)}</ul></details></li>')
        files = sorted(n["f"], key=str.lower)
        paths = [f"{path}/{f}" if path else f for f in files]
        hot = {i for i, p in enumerate(paths) if (p in new_of if side == "before" else p in old_of or p in fixed or p in logs)}
        keep = sorted(hot | set(range(min(SHOW, len(files)))))
        rest = [i for i in range(len(files)) if i not in keep]
        rows += [file_li(paths[i], files[i], side, i in hot) for i in keep]
        if rest:
            rows.append(f'<li class="more"><details><summary>{E(w["more"](len(rest)))}</summary><ul>'
                        + "".join(file_li(paths[i], files[i], side, False) for i in rest) + "</ul></details></li>")
        return "".join(rows)

    title = title or os.path.basename(root)
    kind = "plan" if preview else "result" if moves else "folder"
    if kind == "folder":
        folders = {f.rsplit("/", 1)[0] for f in now if "/" in f}
        lead = f'<p class="sum">{E(w["now"](len({"/".join(f.split("/")[:i]) for f in folders for i in range(1, f.count("/") + 2)}), len(now)))}</p>'
        body = f'<section class="card col one t"><ul>{render(tree(now), "", "after")}</ul></section>'
    else:
        lead = f'<p class="sum">{E(w["not_yet"])}</p>' if preview else ""
        bands = flows(moves, new_of)
        chart = f'<section class="card canvas">{flow_svg(bands, w)}</section>' if bands else ""
        stats = [(f"{len(old_of):,}", w["moved"](preview), ""),
                 (f"{sum(fixed.values()):,}", w["paths"](len(fixed), preview), "")]
        if broken is not None and not preview:
            stats.append((f"{broken:,}", w["broken"], " ok" if broken == 0 else " bad"))
        body = (chart + '<section class="stats">' + "".join(f'<div class="card stat{c}"><b>{n}</b><span>{E(t)}</span></div>' for n, t, c in stats)
                + '</section>'
                + f'<div class="treehead"><label class="tog"><input type="checkbox" id="only" checked><span class="sw" aria-hidden="true"></span>{E(w["only"])}</label></div>'
                + f'<div class="cols"><section class="card col t"><h2>{E(w["before"])}</h2><ul>{render(tree(before), "", "before")}</ul></section>'
                + f'<section class="card col t"><h2>{E(w["after"])}</h2><ul>{render(tree(after), "", "after")}</ul></section></div>')
    page = (PAGE.replace("@LANG@", lang.CODE).replace("@TITLE@", E(f"{title} {w[kind]}"))
            .replace("@HEAD@", E(title)).replace("@LEAD@", lead).replace("@BODY@", body))
    os.makedirs(os.path.dirname(os.path.abspath(out)) or ".", exist_ok=True)
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        f.write(page)


PAGE = """<!DOCTYPE html>
<html lang="@LANG@"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>@TITLE@</title>
<style>
:root{--bg:#f4f5f7;--surface:#fff;--ink:#191f28;--sub:#4e5968;--faint:#626d7a;--line:#e5e8eb;--accent:#3182f6;--accent-soft:#e8f3ff;--accent-ink:#1b64da;--ok:#03a94d;--bad:#e42939;--warn:#fff4dc;--warn-ink:#8a5a00;
--sans:"Pretendard Variable",Pretendard,-apple-system,"Segoe UI","Malgun Gothic","Apple SD Gothic Neo",sans-serif;--mono:ui-monospace,"Cascadia Mono","D2Coding",Consolas,monospace;color-scheme:light}
@media (prefers-color-scheme:dark){:root{--bg:#101114;--surface:#1a1c20;--ink:#eceef1;--sub:#9aa3ad;--faint:#7b8591;--line:#2a2d33;--accent:#4c8dff;--accent-soft:#16243d;--accent-ink:#8db8ff;--ok:#33c37a;--bad:#ff6b76;--warn:#3a2d10;--warn-ink:#f3c661;color-scheme:dark}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.55 var(--sans)}
:focus-visible{outline:2px solid var(--accent);outline-offset:2px;border-radius:8px}
main{max-width:1040px;margin:0 auto;padding:40px 20px 64px}
h1{font-size:26px;letter-spacing:-.02em;margin:0 0 20px}p.sum{margin:-12px 0 20px;color:var(--sub)}
.card{background:var(--surface);border-radius:20px}
.canvas{padding:24px;margin-bottom:12px}svg{width:100%;height:auto;display:block}
.band{fill:none;stroke:var(--accent);stroke-opacity:.22;transition:stroke-opacity .15s}.band:hover{stroke-opacity:.6}
.node{fill:var(--ink)}.lbl{font:13px var(--mono);fill:var(--ink)}.lbl.s{fill:var(--sub)}.cnt{font:600 12px var(--sans);fill:var(--accent-ink)}
.stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:12px;margin:0 0 36px}
.stat{padding:20px 22px}.stat b{display:block;font-size:34px;letter-spacing:-.03em;line-height:1.15;font-variant-numeric:tabular-nums}.stat span{color:var(--sub);font-size:14px}
.stat.ok b{color:var(--ok)}.stat.bad b{color:var(--bad)}
.treehead{display:flex;justify-content:flex-end;margin-bottom:12px}
.tog{display:flex;align-items:center;gap:10px;font-size:14px;cursor:pointer;min-height:44px;position:relative}
.tog input{position:absolute;opacity:0;width:1px;height:1px}
.sw{width:44px;height:26px;border-radius:999px;background:var(--line);box-shadow:inset 0 0 0 2px var(--faint);position:relative;transition:background .2s;flex:none}
.sw::after{content:"";position:absolute;top:3px;left:3px;width:20px;height:20px;border-radius:50%;background:#fff;transition:transform .2s;box-shadow:0 1px 3px rgb(0 0 0/.2)}
.tog input:checked+.sw{background:var(--accent);box-shadow:none}.tog input:checked+.sw::after{transform:translateX(18px)}.tog input:focus-visible+.sw{outline:2px solid var(--accent);outline-offset:2px}
body:has(#only:checked) .t li:not(.hot){display:none}
.cols{display:grid;grid-template-columns:1fr 1fr;gap:12px}.col{padding:16px 16px 20px;min-width:0}.one{max-width:760px}
.col h2{font-size:14px;color:var(--sub);margin:0 0 10px;font-weight:600}
.t ul{list-style:none;margin:0;padding-left:16px}.t>ul{padding-left:0}
.t summary{list-style:none;cursor:pointer;display:flex;flex-wrap:wrap;gap:8px;align-items:center;padding:4px 6px;border-radius:8px;min-height:30px}.t summary::-webkit-details-marker{display:none}
.t summary::before{content:"\\203A";color:var(--faint);width:12px;transition:transform .15s}.t details[open]>summary::before{transform:rotate(90deg)}.t summary:hover{background:var(--bg)}
.nm{font-family:var(--mono);font-size:13px;overflow-wrap:anywhere}.dir>details>summary .nm{font-weight:600}.cnt{color:var(--faint);font-size:12px;font-variant-numeric:tabular-nums}
.file{display:flex;gap:4px 8px;align-items:baseline;flex-wrap:wrap;padding:3px 6px 3px 26px;border-radius:8px}
.file.in{background:var(--accent-soft)}.file.in .note{color:var(--accent-ink);font-weight:600}.file.out .nm{text-decoration:line-through;color:var(--faint)}
.note{font-size:12px;color:var(--sub)}.why{flex-basis:100%;font-size:12.5px;color:var(--sub);display:none}.file:hover .why,.file:focus .why{display:block}
.file.lit{outline:2px solid var(--accent)}
.tag{font-size:11.5px;padding:1px 8px;border-radius:999px;white-space:nowrap}.tag.fix{background:var(--bg);color:var(--sub)}.tag.new{background:var(--accent-soft);color:var(--accent-ink)}
.tag.warn{background:var(--warn);color:var(--warn-ink)}.tag.dim{color:var(--sub);border:1px solid var(--line)}
.more>details>summary{color:var(--faint);font-size:13px;padding-left:12px}
@media (max-width:760px){.cols{grid-template-columns:1fr}.canvas{padding:12px;overflow-x:auto}.canvas svg{min-width:640px}}
@media (prefers-reduced-motion:reduce){*{transition:none!important}}
</style></head><body><main>
<h1>@HEAD@</h1>
@LEAD@
@BODY@
</main>
<script>
document.querySelectorAll(".file[data-pair]").forEach(function(el){
  function lit(on){document.querySelectorAll(".file[data-pair]").forEach(function(x){if(x.dataset.pair===el.dataset.pair)x.classList.toggle("lit",on)})}
  ["mouseenter","focus"].forEach(function(e){el.addEventListener(e,function(){lit(true)})});
  ["mouseleave","blur"].forEach(function(e){el.addEventListener(e,function(){lit(false)})});
});
</script></body></html>
"""


def main(argv):
    if len(argv) < 2 or argv[1] in ("-h", "--help") or "--out" not in argv:
        sys.exit(__doc__)
    out = argv[argv.index("--out") + 1]
    title = argv[argv.index("--title") + 1] if "--title" in argv else None
    log_json = next((a for a in argv[2:] if a.endswith(".json") and a != out), None)
    rewritten, broken = {}, None   # a finished run: read the rewritten texts and the check from the move log next to it
    md = os.path.splitext(log_json)[0] + ".md" if log_json else ""
    if md and os.path.exists(md):
        with open(md, encoding="utf-8") as f:
            t = f.read()
        for m in re.finditer(r"^\| `([^`]+)` \| (\d+) \|$", t, re.M):
            rewritten[m.group(1)] = int(m.group(2))
        m = re.search(r"(?:missing paths|없는 경로) (\d+)", t)
        broken = int(m.group(1)) if m else None
    write(argv[1], log_json, out, title=title, exclude=values_after(argv, "--exclude"), rewritten=rewritten, broken=broken)
    print(f"page -> {out}")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    lang.install()   # --lang ko | en
    sys.exit(main(sys.argv))

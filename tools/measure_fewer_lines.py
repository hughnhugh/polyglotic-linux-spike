import ast
import collections
import json
import pathlib
import re
import subprocess

R = pathlib.Path.cwd()


class C(ast.NodeVisitor):
    def __init__(s):
        s.v = 1

    def visit_If(s, n):
        s.v += 1
        s.generic_visit(n)

    visit_IfExp = visit_If

    def visit_For(s, n):
        s.v += 1
        s.generic_visit(n)

    visit_AsyncFor = visit_For
    visit_While = visit_For

    def visit_BoolOp(s, n):
        s.v += len(n.values) - 1
        s.generic_visit(n)

    def visit_Try(s, n):
        s.v += len(n.handlers)
        s.generic_visit(n)

    visit_TryStar = visit_Try

    def visit_comprehension(s, n):
        s.v += 1 + len(n.ifs)
        s.generic_visit(n)

    def visit_Match(s, n):
        s.v += sum(
            not (isinstance(x.pattern, ast.MatchAs) and x.pattern.pattern is None)
            for x in n.cases
        )
        s.generic_visit(n)

    def visit_FunctionDef(s, n):
        pass

    visit_AsyncFunctionDef = visit_FunctionDef
    visit_Lambda = visit_FunctionDef


def functions():
    out = []
    for p in sorted((R / "src").rglob("*.py")):
        try:
            t = ast.parse(p.read_text())
        except SyntaxError:
            continue
        par = {c: n for n in ast.walk(t) for c in ast.iter_child_nodes(n)}
        for n in ast.walk(t):
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                c = C()
                [c.visit(x) for x in n.body]
                names = [n.name]
                q = par.get(n)
                while q:
                    if isinstance(
                        q, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
                    ):
                        names.append(q.name)
                    q = par.get(q)
                z = n.end_lineno - n.lineno + 1
                out.append(
                    {
                        "file": str(p.relative_to(R)),
                        "line": n.lineno,
                        "name": ".".join(reversed(names)),
                        "lines": z,
                        "complexity": c.v,
                        "score": z * c.v,
                    }
                )
    return out


def dups(folder, m=8):
    buckets = collections.defaultdict(list)
    for p in sorted((R / folder).rglob("*.py")):
        lines = p.read_text().splitlines()
        norm = [re.sub(r"\s+", "", x.split("#", 1)[0]) for x in lines]
        for i in range(len(lines) - m + 1):
            k = tuple(norm[i : i + m])
            if all(k):
                buckets[k].append((str(p.relative_to(R)), i, norm))
    groups = []
    for occ in buckets.values():
        loc = []
        for x in occ:
            if not any(x[0] == y[0] and abs(x[1] - y[1]) < m for y in loc):
                loc.append(x)
        if len(loc) < 2:
            continue
        length = m
        while (
            all(i + length < len(n) and n[i + length] for p, i, n in loc)
            and len({n[i + length] for p, i, n in loc}) == 1
        ):
            length += 1
        left = [n[i - 1] if i and n[i - 1] else None for p, i, n in loc]
        if left[0] is not None and len(set(left)) == 1:
            continue
        groups.append(
            {
                "lines": length,
                "occurrences": [{"file": p, "line": i + 1} for p, i, n in loc],
            }
        )
    best = {}
    for g in groups:
        k = tuple((x["file"], x["line"]) for x in g["occurrences"])
        if k not in best or g["lines"] > best[k]["lines"]:
            best[k] = g
    vals = sorted(
        best.values(),
        key=lambda g: g["lines"] * (len(g["occurrences"]) - 1),
        reverse=True,
    )
    return {
        "groups": len(vals),
        "duplicate_lines": sum(g["lines"] * (len(g["occurrences"]) - 1) for g in vals),
        "top": vals[:30],
    }


def hot():
    sizes = {
        str(p.relative_to(R)): len(p.read_text().splitlines())
        for p in (R / "src").rglob("*.py")
    }
    raw = subprocess.check_output(
        [
            "git",
            "log",
            "--since=2026-11-01",
            "--format=COMMIT:%H",
            "--name-only",
            "--",
            "src",
        ],
        cwd=R,
        text=True,
    )
    co = collections.Counter()
    seen = set()
    for x in raw.splitlines():
        if x.startswith("COMMIT:"):
            seen = set()
        elif x in sizes and x not in seen:
            co[x] += 1
            seen.add(x)
    return sorted(
        [
            {"file": p, "lines": sizes[p], "commits": n, "score": sizes[p] * n}
            for p, n in co.items()
        ],
        key=lambda x: x["score"],
        reverse=True,
    )[:20]


f = functions()
o = {
    "functions_over_150": sorted(
        [x for x in f if x["lines"] > 150], key=lambda x: x["lines"], reverse=True
    ),
    "complexity_over_25": sorted(
        [x for x in f if x["complexity"] > 25],
        key=lambda x: x["complexity"],
        reverse=True,
    ),
    "worst_product": sorted(f, key=lambda x: x["score"], reverse=True)[:20],
    "dup_src": dups("src"),
    "dup_tests": dups("tests"),
    "hotspots": hot(),
}
pathlib.Path("/tmp/analysis1280.json").write_text(json.dumps(o, indent=2))
print(
    {
        k: len(v) if isinstance(v, list) else (v["groups"], v["duplicate_lines"])
        for k, v in o.items()
    }
)

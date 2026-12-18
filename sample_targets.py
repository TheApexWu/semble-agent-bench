"""Draw target files for a new question set on your own repo, and print each file's docstrings and top-level
defs so a question can be written about what the file does without reading it line by line.
    python3 sample_targets.py /path/to/repo [N] [--exclude used.txt]
Picks tracked .py files with >= 40 lines, outside tests, with random.Random(11)."""
import argparse, ast, random, subprocess
ap = argparse.ArgumentParser(); ap.add_argument("repo"); ap.add_argument("n", type=int, nargs="?", default=30)
ap.add_argument("--exclude", help="file of repo-relative paths already used as gold"); ap.add_argument("--seed", type=int, default=11)
a = ap.parse_args()
used = set(open(a.exclude).read().split()) if a.exclude else set()
files = subprocess.run(["git", "-C", a.repo, "ls-files", "*.py"], capture_output=True, text=True).stdout.split()
pool = []
for f in files:
    if f in used or "/tests/" in "/" + f or f.split("/")[-1].startswith("test_"): continue
    try: n = sum(1 for _ in open(f"{a.repo}/{f}", errors="ignore"))
    except OSError: continue
    if n >= 40: pool.append((f, n))
pool.sort()
print(f"tracked .py {len(files)}, eligible {len(pool)}")
for f, n in sorted(random.Random(a.seed).sample(pool, min(a.n, len(pool)))):
    print(f"\n### {f} ({n} lines)")
    try: t = ast.parse(open(f"{a.repo}/{f}", errors="ignore").read())
    except SyntaxError: print("  (syntax error)"); continue
    for l in (ast.get_docstring(t) or "").strip().splitlines()[:3]: print("  doc:", l[:160])
    for node in [x for x in t.body if isinstance(x, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))][:12]:
        d = (ast.get_docstring(node) or "").strip().splitlines()
        print(f"  {'class' if isinstance(node, ast.ClassDef) else 'def'} {node.name}: {d[0][:120] if d else ''}")

"""Flag non-symbol questions that give the answer away: a word in the question equal to a file stem or to a
snake_case / CamelCase def or class name in the repo lets grep find the file without understanding anything.
Symbol questions are meant to name the symbol and are skipped. Also checks every gold file exists.
    python3 leak_check.py /path/to/repo queries.jsonl"""
import ast, json, os, re, subprocess, sys
repo, qpath = sys.argv[1], sys.argv[2]
Q = [json.loads(l) for l in open(qpath) if l.strip()]
missing = [(q["id"], f) for q in Q for f in q["relevant"] if not os.path.exists(os.path.join(repo, f))]
print("gold files missing from the repo:", missing or "none")
stems, idents = set(), set()
for f in subprocess.run(["git", "-C", repo, "ls-files", "*.py"], capture_output=True, text=True).stdout.split():
    stems.add(os.path.basename(f)[:-3].lower())
    try: t = ast.parse(open(os.path.join(repo, f), errors="ignore").read())
    except (SyntaxError, OSError): continue
    for n in ast.walk(t):
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and ("_" in n.name.strip("_") or re.search(r"[a-z][A-Z]", n.name)):
            idents.add(n.name.lower())
flags = {}
for q in Q:
    if q["category"] == "symbol": continue
    toks = set(re.findall(r"[a-z0-9_]+", q["query"].lower()))
    hit = sorted(t for t in toks if t in idents or ("_" in t and t in stems) or (t in stems and len(t) > 3))
    if hit: flags[q["id"]] = hit
print("leak flags:", flags or "none")

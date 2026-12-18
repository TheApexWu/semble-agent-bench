"""Does the stock agent find the answer by recalling the repo rather than searching it? Run after grade.py.
A: the first tool call already returned <=3 files, one of them gold.
B: the first call is a Grep for a code identifier (snake_case / CamelCase) that is not in the question,
   i.e. a name the agent brought with it. High A and B on a public repo, low on an unseen one, points to memorization."""
import collections, json, os, re, statistics
HERE = os.path.dirname(os.path.abspath(__file__))
Q = {q["id"]: q for q in map(json.loads, open(os.environ.get("QUERIES", f"{HERE}/queries.jsonl")))}
OUT = os.environ.get("OUT", f"{HERE}/runs")
G = json.load(open(f"{HERE}/graded.json"))
norm = lambda s: re.sub(r"[^a-z0-9]", "", s.lower())
FILE = re.compile(r"^([\w./-]+\.\w+)(?::\d+(?:[:-]|$)|$)")

def result_files(text):
    return sorted({m.group(1) for line in text.splitlines() if (m := FILE.match(line.strip()))})

def calls_of(f):
    calls, pending = [], {}
    for line in open(f):
        e = json.loads(line)
        if e.get("type") not in ("assistant", "user"): continue
        content = e["message"]["content"]
        if not isinstance(content, list): continue
        for b in content:
            if b.get("type") == "tool_use":
                pending[b["id"]] = len(calls); calls.append([b["name"], b["input"], ""])
            elif b.get("type") == "tool_result" and b.get("tool_use_id") in pending:
                c = b.get("content"); calls[pending[b["tool_use_id"]]][2] = c if isinstance(c, str) else json.dumps(c)
    return calls

out = collections.defaultdict(list)
for g in G:
    calls = calls_of(f"{OUT}/{g['arm']}-{g['qid']}-r{g['rep']}.transcript.jsonl")
    q = Q[g["qid"]]; gold = q["relevant"]
    is_gold = lambda p: any(p == x or p.endswith("/" + x) or x.endswith("/" + p.lstrip("./")) for x in gold)
    r = dict(qid=g["qid"], n=len(calls), first=calls[0][0] if calls else None)
    if calls:
        files = result_files(calls[0][2])
        r["files"] = len(files); r["gold_in_first"] = any(is_gold(p) for p in files)
        pat = calls[0][1].get("pattern", "") if calls[0][0] == "Grep" else ""
        code_like = [w for w in re.findall(r"[A-Za-z_][A-Za-z0-9_]*", pat) if "_" in w.strip("_") or re.search(r"[a-z][A-Z]|[A-Z]{2,}[a-z]", w)]
        r["unseen_ident"] = [w for w in code_like if norm(w) not in norm(q["query"])]
    out[g["arm"]].append(r)

for arm in ("stock", "semble"):
    R = out[arm]
    if not R: continue
    a = [r for r in R if r.get("gold_in_first") and r["files"] <= 3]
    b = [r for r in R if r.get("unseen_ident")]
    print(f"== {arm}: {len(R)} runs")
    print(f"  A  first call returned <=3 files incl. a gold file: {len(a)}")
    print(f"  B  first call greps a code identifier not in the question: {len(b)} (of those, first call already held gold: {sum(bool(r.get('gold_in_first')) for r in b)})")
    print(f"  median tool calls: {statistics.median(r['n'] for r in R)}  first tools: {dict(collections.Counter(r['first'] for r in R))}")
    print("  B examples:", [(r["qid"], r["unseen_ident"][:3]) for r in b[:8]])

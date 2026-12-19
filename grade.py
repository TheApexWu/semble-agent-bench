"""Grade runs/: correct = the final answer names a file in the query's `relevant` list. Smoke runs (rep 0) are skipped.
Primary metric: total billed tokens (input + output + cache read + cache creation) per correct answer, semble / stock,
with a paired bootstrap over queries. Prints a positive and a negative control on the grader first.
    python3 grade.py            # env: QUERIES, REPOS_ROOT, OUT, EXCLUDE (file of query ids to drop)"""
import glob, json, os, random, re, statistics as st
import tiktoken  # pip install tiktoken; only for the tool-result token count
ENC = tiktoken.get_encoding("cl100k_base")
HERE = os.path.dirname(os.path.abspath(__file__))
QUERIES = os.environ.get("QUERIES", f"{HERE}/queries.jsonl")
ROOT = os.environ.get("REPOS_ROOT", os.path.expanduser("~/.cache/semble-bench"))
OUT = os.environ.get("OUT", f"{HERE}/runs")
EXF = os.environ.get("EXCLUDE", f"{HERE}/exclude.txt")
EXCL = set(open(EXF).read().split()) if os.path.exists(EXF) else set()
Q = {}
for d in map(json.loads, open(QUERIES)):
    if d["id"] in EXCL: continue
    d["cwd"], d["checkout"] = os.path.join(ROOT, d["cwd"]), os.path.join(ROOT, d["checkout"])
    Q[d["id"]] = d
print(f"queries graded: {len(Q)} (excluded: {sorted(EXCL) or 'none'})")
PATH_RE = re.compile(r"[\w./-]+\.(?:py|sql|sh)\b")

def rel_forms(q):
    """The gold paths as written (relative to the checkout) and relative to cwd, since the agent may answer either way."""
    cwd_rel = os.path.relpath(q["cwd"], q["checkout"])
    out = set()
    for r in q["relevant"]:
        out.add(r)
        if not r.startswith(".."):
            rr = os.path.relpath(r, cwd_rel) if cwd_rel != "." else r
            if not rr.startswith(".."): out.add(rr)
    return out

def answer_paths(text, q):
    ps = set()
    for m in PATH_RE.findall(text or ""):
        m = m[2:] if m.startswith("./") else m
        if m.startswith(q["cwd"] + "/"): m = m[len(q["cwd"]) + 1:]
        ps.add(m)
    return ps

def correct(paths, q):
    forms = rel_forms(q)
    return any(p in forms or any(p.endswith("/" + f) for f in forms) for p in paths)

def tool_result_tokens(lines):
    n = 0
    for d in lines:
        if d.get("type") != "user": continue
        for c in (d.get("message", {}).get("content") or []):
            if isinstance(c, dict) and c.get("type") == "tool_result":
                body = c.get("content")
                if isinstance(body, list): body = "\n".join(x.get("text", "") for x in body if isinstance(x, dict))
                n += len(ENC.encode(str(body or ""), disallowed_special=()))
    return n

def final_result(path):
    res = None
    for l in open(path):
        try: d = json.loads(l)
        except Exception: continue
        if d.get("type") == "result": res = d
    return res

NAME_RE = re.compile(r".*/([a-z_]+)-([A-Za-z0-9]+)-r(\d+)\.transcript\.jsonl$")
rows = []
for f in sorted(glob.glob(f"{OUT}/*.transcript.jsonl")):
    m = NAME_RE.match(f)
    if not m: continue
    arm, qid, rep = m.groups()
    if rep == "0" or qid not in Q: continue
    lines = []
    for l in open(f):
        try: lines.append(json.loads(l))
        except Exception: pass
    res = next((d for d in reversed(lines) if d.get("type") == "result"), None)
    tools = [c["name"] for d in lines if d.get("type") == "assistant" for c in d.get("message", {}).get("content", []) if c.get("type") == "tool_use"]
    mu = (res or {}).get("modelUsage") or {}
    tok = sum(v.get("inputTokens", 0) + v.get("outputTokens", 0) + v.get("cacheReadInputTokens", 0) + v.get("cacheCreationInputTokens", 0) for v in mu.values())
    q = Q[qid]; text = (res or {}).get("result", "") if res and not res.get("is_error") else ""
    rows.append(dict(arm=arm, qid=qid, rep=int(rep), ok=bool(res) and not res.get("is_error"), correct=correct(answer_paths(text, q), q),
                     tokens=tok, cost=(res or {}).get("total_cost_usd", 0.0), tr_tokens=tool_result_tokens(lines), ntools=len(tools),
                     semble_calls=sum(t.startswith("mcp__semble") for t in tools), secs=((res or {}).get("duration_ms") or 0) / 1000, cat=q["category"],
                     first_tool=tools[0] if tools else None, used_grep="Grep" in tools, used_semble=any(t.startswith("mcp__semble") for t in tools)))
json.dump(rows, open(f"{HERE}/graded.json", "w"), indent=0)

# Grader controls. Positive: the key itself is graded correct. Negative: each answer graded against another
# query's key (rotated by 7, skipping pairs that share a gold file) should almost never count as correct.
pos = sum(correct({sorted(rel_forms(q))[0]}, q) for q in Q.values())
ids = sorted(Q); rot = {ids[i]: Q[ids[(i + 7) % len(ids)]] for i in range(len(ids))}
neg_hits = neg_n = 0
for r in rows:
    other = rot[r["qid"]]
    if set(other["relevant"]) & set(Q[r["qid"]]["relevant"]): continue
    res = final_result(f"{OUT}/{r['arm']}-{r['qid']}-r{r['rep']}.transcript.jsonl")
    neg_n += 1; neg_hits += correct(answer_paths((res or {}).get("result", ""), Q[r["qid"]]), other)
print(f"grader positive control: {pos}/{len(Q)} correct when answering the key itself")
print(f"grader negative control: {neg_hits}/{neg_n} 'correct' against another query's key (no shared gold)")

def summ(rs):
    n = len(rs); c = sum(r["correct"] for r in rs); t = sum(r["tokens"] for r in rs)
    return dict(n=n, errors=sum(not r["ok"] for r in rs), acc=c / n, correct=c, tokens_total=t, tok_per_run=t / n, tok_per_correct=t / max(c, 1),
                cost_per_correct=sum(r["cost"] for r in rs) / max(c, 1), tr_per_run=sum(r["tr_tokens"] for r in rs) / n,
                tools_per_run=sum(r["ntools"] for r in rs) / n, semble_share=sum(r["semble_calls"] > 0 for r in rs) / n, secs=st.median(r["secs"] for r in rs))
ARMS = sorted({r["arm"] for r in rows}, key=lambda a: (a != "stock", a))
S = {a: summ([r for r in rows if r["arm"] == a]) for a in ARMS}
for a, s in S.items(): print(a, {k: (round(v, 4) if isinstance(v, float) else v) for k, v in s.items()})
rng = random.Random(11); qs = sorted({r["qid"] for r in rows}); by = {(r["arm"], r["qid"]): [] for r in rows}
for r in rows: by[(r["arm"], r["qid"])].append(r)
def tpc(a, samp):
    rs = [x for q in samp for x in by.get((a, q), [])]; c = sum(x["correct"] for x in rs)
    return sum(x["tokens"] for x in rs) / max(c, 1)
samples = [[rng.choice(qs) for _ in qs] for _ in range(2000)]
for arm in [a for a in ARMS if a != "stock"]:
    if "stock" not in S: break
    ratio = S[arm]["tok_per_correct"] / S["stock"]["tok_per_correct"]
    bs = sorted(tpc(arm, s) / tpc("stock", s) for s in samples)
    print(f"PRIMARY tokens/correct {arm}/stock = {ratio:.3f}  95% bootstrap CI (paired, over queries): {bs[50]:.3f} - {bs[1949]:.3f}"
          f"  | tool-result tokens per run {arm}/stock = {S[arm]['tr_per_run'] / max(S['stock']['tr_per_run'], 1):.3f}")
    for cat in sorted({q["category"] for q in Q.values()}):
        a = {x: [r for r in rows if r["arm"] == x and r["cat"] == cat] for x in ("stock", arm)}
        if not all(a.values()): continue
        s = {x: summ(v) for x, v in a.items()}
        print(f"    {cat:<13} acc stock/{arm} {s['stock']['acc']:.3f} / {s[arm]['acc']:.3f} | tok/correct ratio {s[arm]['tok_per_correct'] / s['stock']['tok_per_correct']:.3f}")

# Tool choice per arm and question type: did the agent grep on symbol questions and use semble on the others?
print("\ntool choice (share of runs): first tool Grep / first tool semble / used Grep at all / used semble at all / accuracy")
for arm in ARMS:
    for cat in sorted({q["category"] for q in Q.values()}):
        rs = [r for r in rows if r["arm"] == arm and r["cat"] == cat]
        if not rs: continue
        n = len(rs); f = lambda k: sum(k(r) for r in rs) / n
        print(f"  {arm:<14} {cat:<13} n={n:<4} {f(lambda r: r['first_tool'] == 'Grep'):.2f} / {f(lambda r: str(r['first_tool']).startswith('mcp__semble')):.2f}"
              f" / {f(lambda r: r['used_grep']):.2f} / {f(lambda r: r['used_semble']):.2f} / {f(lambda r: r['correct']):.2f}")

"""Every (arm, query, rep) once, shuffled so neither arm runs at a quieter time of day.
    python3 make_schedule.py queries.jsonl --reps 3 > schedule.txt"""
import argparse, json, random
ap = argparse.ArgumentParser(); ap.add_argument("queries"); ap.add_argument("--reps", type=int, default=3); ap.add_argument("--seed", type=int, default=11); ap.add_argument("--arms", default="stock,semble")
a = ap.parse_args()
ids = [json.loads(l)["id"] for l in open(a.queries) if l.strip()]
rows = [(arm, q, r) for arm in a.arms.split(",") for q in ids for r in range(1, a.reps + 1)]
random.Random(a.seed).shuffle(rows)
print("\n".join(f"{arm} {q} {r}" for arm, q, r in rows))

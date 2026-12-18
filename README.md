# Agent benchmark: Claude Code with and without semble

Each run gives a fresh headless Claude Code session (Sonnet 5.5) one question and the prompt
"Which file(s) implement this? Answer with repo-relative paths only." Two arms:

- **stock**: Read, Grep, Glob only.
- **semble**: the same tools plus the semble MCP server, with semble's agent instructions appended to the system prompt:
  `semble_instructions_22a6c4c.md` by default (the text used for the numbers below), or set
  `INSTRUCTIONS=semble_instructions_main.md` for the text semble ships since #345 (`src/semble/agents/body_mcp.md` at 3d5e008).

A run is correct when its final answer names a file in the query's `relevant` list. The primary metric is total
billed tokens (input + output + cache read + cache creation, from the run's `result` event) per correct answer,
semble / stock, with a paired bootstrap CI over queries. Accuracy is reported next to it, since a token saving
with lower accuracy is not a saving.

## Requirements

- Claude Code CLI (tested with 2.1.296) and `semble` with the `mcp` extra.
- Auth through `CLAUDE_CODE_OAUTH_TOKEN` (from `claude setup-token`) or `ANTHROPIC_API_KEY`. Every run gets its own empty
  config dir, so a normal login is not seen, and neither are your user-level CLAUDE.md, memory or MCP servers;
  `--restricted` also skips settings files. A CLAUDE.md inside the repo under test would still be read (none of the 9
  public repos has one).
- Python 3.10+, and `tiktoken` for grading (`pip install tiktoken`).

## Run the 40 public queries

These are 40 of semble's own Python annotations (`benchmarks/annotations` in semble, MIT; 14 architecture, 17 semantic,
9 symbol) on its 9 Python benchmark repos, at the commits in `repos.tsv`.

```bash
export REPOS_ROOT=~/.cache/semble-bench CLAUDE_CODE_OAUTH_TOKEN=...
while IFS=$'\t' read -r name url sha; do
  [ -d "$REPOS_ROOT/$name" ] || git clone -q "$url" "$REPOS_ROOT/$name"; git -C "$REPOS_ROOT/$name" checkout -q "$sha"
done < repos.tsv
cp queries.public.jsonl queries.jsonl
python3 make_schedule.py queries.jsonl --reps 3 > schedule.txt   # 240 runs, shuffled
./run_all.sh            # WORKERS=2 by default; a smoke run per arm first; retries runs that hit a usage limit
python3 grade.py        # prints grader controls, per-arm totals, the ratio, its CI and a per-category split
python3 memorization_check.py
```

## Run it on your own repo

1. `python3 sample_targets.py /path/to/repo 30` draws files at random and prints their docstrings and defs.
2. Write one question per file into `queries.jsonl`, the same fields as `queries.public.jsonl`. `cwd` (where the agent
   starts) and `checkout` (what `relevant` paths are relative to) may be absolute.
3. `python3 leak_check.py /path/to/repo queries.jsonl` flags any non-symbol question that contains a file stem or a
   snake_case/CamelCase name from the repo, since grep can then find the file without understanding the question.
4. Schedule, run and grade as above. Query ids listed in `exclude.txt` are dropped before grading.

## What we got (semble 0.9.0 at 22a6c4c, before #344 and #345; details in #348)

| repo set | tokens per correct answer, semble / stock | 95% CI | accuracy, stock / semble |
|---|---|---|---|
| 9 public Python repos | 1.36 | 1.21 to 1.52 | 96.7% / 97.5% |
| one private repo the model has never seen | 0.87 | 0.72 to 1.05 | 96.7% / 98.3% |

120 graded runs per arm in each set (40 queries x 3). The grader's positive control is 40/40 and its negative
control 0 in both sets.

`memorization_check.py` explains most of the gap: on the public repos the stock agent's first call already returned
the answer file (among 3 or fewer) in 91 of 120 runs, often by grepping for a name that is not in the question.
On the private repo that happened in 18.

## Files

| file | what it does |
|---|---|
| `run_one.sh` | one run: `./run_one.sh stock q01 1`; transcript in `runs/` |
| `run_all.sh` | warms semble's indexes, smoke runs both arms, then runs `schedule.txt` |
| `make_schedule.py` | every arm x query x rep once, shuffled |
| `grade.py` | correctness, tokens, controls, bootstrap; writes `graded.json` |
| `memorization_check.py` | first-call hits and greps for identifiers the question never mentions |
| `sample_targets.py`, `leak_check.py` | building and checking a new question set |
| `semble_instructions_22a6c4c.md`, `semble_instructions_main.md` | what the semble arm is told: the version used here, and the current one |
| `queries.public.jsonl`, `repos.tsv` | the public question set and the pinned repos |

Settings you can change through the environment: `MODEL` (default `claude-sonnet-5-5`), `INSTRUCTIONS`, `CLAUDE_BIN`, `SEMBLE_BIN`,
`REPOS_ROOT`, `QUERIES`, `OUT`, `WORKERS`, `PY`.

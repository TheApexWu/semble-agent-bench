#!/bin/bash
# usage: run_one.sh ARM QID REP      ARM = stock | semble
# One headless Claude Code run for one query, in a fresh config dir so no user settings, memory or MCP servers leak in.
set -u
ARM=$1 QID=$2 REP=$3
HERE=$(cd "$(dirname "$0")" && pwd)
QUERIES=${QUERIES:-$HERE/queries.jsonl}
REPOS_ROOT=${REPOS_ROOT:-$HOME/.cache/semble-bench}
OUT=${OUT:-$HERE/runs}
CLAUDE_BIN=${CLAUDE_BIN:-claude}
SEMBLE_BIN=${SEMBLE_BIN:-$(command -v semble)}
PY=${PY:-python3}
MODEL=${MODEL:-claude-sonnet-5-5}
# semble_instructions_22a6c4c.md reproduces the #348 numbers; semble_instructions_main.md is the text semble ships now
# arm -> instructions: semble = the text behind the #348 numbers; semble_main = what semble ships now;
# hybrid_small / hybrid_rules = the two wordings proposed in #348. INSTRUCTIONS overrides any of them.
case $1 in
  semble_main) DEFAULT_INSTR=semble_instructions_main.md ;;
  hybrid_small) DEFAULT_INSTR=semble_instructions_hybrid_small.md ;;
  hybrid_rules) DEFAULT_INSTR=semble_instructions_hybrid_rules.md ;;
  *) DEFAULT_INSTR=semble_instructions_22a6c4c.md ;;
esac
INSTRUCTIONS=${INSTRUCTIONS:-$HERE/$DEFAULT_INSTR}
[ -f "$INSTRUCTIONS" ] || { echo "INSTRUCTIONS file not found: $INSTRUCTIONS"; exit 1; }
[ -n "${CLAUDE_CODE_OAUTH_TOKEN:-}${ANTHROPIC_API_KEY:-}" ] || { echo "set CLAUDE_CODE_OAUTH_TOKEN (claude setup-token) or ANTHROPIC_API_KEY"; exit 1; }
mkdir -p "$OUT" "$HERE/cc-config"
NAME=$ARM-$QID-r$REP
grep -qs '"type":"result"' "$OUT/$NAME.transcript.jsonl" && { echo "$NAME already done"; exit 0; }
# cwd in queries.jsonl may be relative to REPOS_ROOT or absolute
IFS=$'\t' read -r CWD QUERY < <("$PY" -c '
import json, os, sys
for line in open(sys.argv[1]):
    d = json.loads(line)
    if d["id"] == sys.argv[2]: print(os.path.join(sys.argv[3], d["cwd"]) + "\t" + d["query"])' "$QUERIES" "$QID" "$REPOS_ROOT")
[ -n "${CWD:-}" ] || { echo "unknown query $QID"; exit 1; }
CFG=$(mktemp -d "$HERE/cc-config/$NAME.XXXX")
ARGS=(--restricted --tools Read,Grep,Glob --strict-mcp-config --no-session-persistence --model "$MODEL" --output-format stream-json --verbose)
case $ARM in
  stock) ;;
  semble|semble_main|hybrid_small|hybrid_rules)
    [ -n "$SEMBLE_BIN" ] || { echo "semble not found: set SEMBLE_BIN"; exit 1; }
    printf '{"mcpServers": {"semble": {"type": "stdio", "command": "%s", "args": []}}}\n' "$SEMBLE_BIN" > "$CFG/mcp-semble.json"
    ARGS+=(--mcp-config "$CFG/mcp-semble.json" --append-system-prompt "$(cat "$INSTRUCTIONS")"
           --allowedTools mcp__semble__search mcp__semble__find_related) ;;
  *) echo "unknown arm $ARM"; exit 1 ;;
esac
PROMPT=$(printf 'Which file(s) implement this? Answer with repo-relative paths only.\n\nQuestion: %s' "$QUERY")
start=$(date +%s)
# perl alarm = a 600 s timeout that also works on macOS; /dev/null so claude -p cannot eat a calling script's stdin
(cd "$CWD" && CLAUDE_CONFIG_DIR="$CFG" DISABLE_AUTOUPDATER=1 \
  perl -e 'alarm 600; exec @ARGV' "$CLAUDE_BIN" -p "$PROMPT" "${ARGS[@]}" < /dev/null > "$OUT/$NAME.transcript.jsonl" 2> "$OUT/$NAME.err")
rc=$?
printf '{"name":"%s","rc":%d,"secs":%d}\n' "$NAME" "$rc" "$(( $(date +%s) - start ))" >> "$OUT/_runlog.jsonl"
echo "$NAME rc=$rc"

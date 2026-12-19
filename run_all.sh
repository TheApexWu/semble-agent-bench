#!/bin/bash
# Runs schedule.txt (lines "ARM QID REP") with WORKERS parallel runs. Smoke run first (rep 0, not graded).
# Retries a run that hit a usage or rate limit, after 15 min, up to 8 times.
set -u
export HERE=$(cd "$(dirname "$0")" && pwd)
export QUERIES=${QUERIES:-$HERE/queries.jsonl} REPOS_ROOT=${REPOS_ROOT:-$HOME/.cache/semble-bench} OUT=${OUT:-$HERE/runs}
export SEMBLE_BIN=${SEMBLE_BIN:-$(command -v semble)} PY=${PY:-python3}
WORKERS=${WORKERS:-2}; LOG=$HERE/_driver.log
mkdir -p "$OUT"
say () { echo "$(date '+%F %T') $*" | tee -a "$LOG"; }
say "driver start pid $$"
# 1. pre-build semble indexes so index time is not charged to the first query of each repo
for d in $("$PY" -c "import json,os,sys;print('\n'.join(sorted({os.path.join(sys.argv[2], json.loads(l)['cwd']) for l in open(sys.argv[1])})))" "$QUERIES" "$REPOS_ROOT"); do
  "$SEMBLE_BIN" search "warmup" "$d" -k 1 --max-snippet-lines 0 > /dev/null 2>&1 && say "warm ok $d" || say "warm FAIL $d"
done
ok_run () { "$PY" - "$1" <<'PY'
import json,sys
r=None
for l in open(sys.argv[1]):
    try: d=json.loads(l)
    except Exception: continue
    if d.get("type")=="result": r=d
print("ok" if r and not r.get("is_error") else "bad:"+str((r or {}).get("result"))[:160].replace("\n"," "))
PY
}
# 2. smoke on the first query, both arms
Q1=$("$PY" -c "import json,sys;print(json.loads(open(sys.argv[1]).readline())['id'])" "$QUERIES")
ARMS=${ARMS:-"stock semble"}
for arm in $ARMS; do
  bash "$HERE/run_one.sh" $arm "$Q1" 0 >> "$LOG" 2>&1
  v=$(ok_run "$OUT/$arm-$Q1-r0.transcript.jsonl"); say "smoke $arm: $v"
  case $v in ok) ;; *) say "SMOKE FAILED, stopping"; exit 1 ;; esac
done
for arm in $ARMS; do [ "$arm" = stock ] && continue
  grep -q 'mcp__semble__search' "$OUT/$arm-$Q1-r0.transcript.jsonl" && say "smoke $arm used semble" || say "WARN smoke $arm did not call semble"
done
# 3. the schedule
one () {
  arm=$1 q=$2 rep=$3
  for try in 1 2 3 4 5 6 7 8; do
    bash "$HERE/run_one.sh" "$arm" "$q" "$rep" > /dev/null 2>&1
    T="$OUT/$arm-$q-r$rep.transcript.jsonl"
    if grep -qiE 'usage limit|rate.?limit|429|overloaded|Failed to authenticate' "$T" 2>/dev/null && ! grep -q '"is_error":false' "$T"; then
      mv "$T" "$OUT/retry-$arm-$q-r$rep-$(date +%s).jsonl"
      echo "$(date '+%F %T') limit/auth on $arm-$q-r$rep try $try, sleeping 900s" >> "$LOG"; sleep 900
    else echo "$(date '+%F %T') done $arm-$q-r$rep" >> "$LOG"; return 0; fi
  done
  echo "$(date '+%F %T') GAVE UP $arm-$q-r$rep" >> "$LOG"
}
export -f one; export LOG
xargs -P "$WORKERS" -L 1 bash -c 'one "$@"' _ < "$HERE/schedule.txt"
say "schedule finished: $(grep -c ' done ' "$LOG") done lines"

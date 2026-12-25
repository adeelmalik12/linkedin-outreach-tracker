#!/usr/bin/env bash
# Smoke test for linkedin-outreach-tracker.
# Runs a full workflow against throwaway databases and checks every step.
# Exits non-zero on the first failure. Usage: ./smoke_test.sh
set -euo pipefail

cd "$(dirname "$0")"
PY="python3 tracker.py"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
DB="$TMP/outreach.db"
TODAY="$(date +%F)"

check() { # check <description> <command...>
    local desc="$1"; shift
    if ! "$@" > "$TMP/out.txt" 2>&1; then
        echo "FAIL: $desc (command failed)"; cat "$TMP/out.txt"; exit 1
    fi
    echo "ok: $desc"
}

expect() { # expect <description> <needle> <command...>
    local desc="$1" needle="$2"; shift 2
    if ! "$@" > "$TMP/out.txt" 2>&1; then
        echo "FAIL: $desc (command failed)"; cat "$TMP/out.txt"; exit 1
    fi
    if ! grep -qF "$needle" "$TMP/out.txt"; then
        echo "FAIL: $desc (missing '$needle')"; cat "$TMP/out.txt"; exit 1
    fi
    echo "ok: $desc"
}

expect_fail() { # expect_fail <description> <command...>
    local desc="$1"; shift
    if "$@" > "$TMP/out.txt" 2>&1; then
        echo "FAIL: $desc (command should have failed)"; cat "$TMP/out.txt"; exit 1
    fi
    echo "ok: $desc"
}

echo "== full workflow =="
expect "add prospect" "Ada Lovelace" $PY --db "$DB" add \
    --name "Ada Lovelace" --role "Head of Content" \
    --company "Analytical Engines Ltd" \
    --url "https://www.linkedin.com/in/ada-lovelace-example" \
    --source "LinkedIn search" --notes "Fictional sample"
expect "list shows prospect" "Ada Lovelace" $PY --db "$DB" list
expect "connection request with note" "Ada Lovelace" $PY --db "$DB" request \
    --id 1 --note "Hi Ada, loved your post on retention."
expect "pitch logged" "Ada Lovelace" $PY --db "$DB" pitch --id 1 \
    --text "Hi Ada, I edit long-form and Shorts for creators — want a sample cut?"
expect "reply logged" "Interested" $PY --db "$DB" reply --id 1 \
    --summary "Interested, asked for rates" --next-step "Send rates and a sample"
check "stage to connected" $PY --db "$DB" stage --id 1 --stage connected
check "stage to pitched" $PY --db "$DB" stage --id 1 --stage pitched
check "stage to replied" $PY --db "$DB" stage --id 1 --stage replied
check "stage to negotiating" $PY --db "$DB" stage --id 1 --stage negotiating
expect "follow-up set" "$TODAY" $PY --db "$DB" followup --id 1 --due "$TODAY" \
    --note "Send the sample cut"
expect "follow-up due today" "Ada Lovelace" $PY --db "$DB" due
check "stage to won" $PY --db "$DB" stage --id 1 --stage won
check "mark follow-up done" $PY --db "$DB" done --id 1
expect "no follow-ups due after done" "(none)" $PY --db "$DB" due

echo "== stats =="
$PY --db "$DB" --json stats > "$TMP/stats.json"
python3 - "$TMP/stats.json" <<'PYEOF'
import json, sys
s = json.load(open(sys.argv[1]))
assert s["prospects"] == 1, s
assert s["connection_requests"] == 1, s
assert s["connection_requests_with_note"] == 1, s
assert s["pitches_sent"] == 1, s
assert s["replies_received"] == 1, s
assert s["reply_rate_percent"] == 100.0, s
assert s["deals_won"] == 1, s
assert s["deals_lost"] == 0, s
assert s["followups_due"] == 0, s
assert s["by_stage"] == {"won": 1}, s
print("ok: stats values correct")
PYEOF

echo "== show + export =="
expect "show has stage history" "stage_history" $PY --db "$DB" show --id 1
check "export all tables" $PY --db "$DB" export --out "$TMP/csv"
grep -q "Ada Lovelace" "$TMP/csv/prospects.csv" || { echo "FAIL: prospects.csv"; exit 1; }
grep -q "sample cut" "$TMP/csv/pitches.csv" || { echo "FAIL: pitches.csv"; exit 1; }
grep -q "Interested" "$TMP/csv/replies.csv" || { echo "FAIL: replies.csv"; exit 1; }
echo "ok: CSV exports contain the workflow data"

echo "== import sample data =="
check "import sample prospects" $PY --db "$TMP/demo.db" import \
    --table prospects --file sample_data/prospects.csv
$PY --db "$TMP/demo.db" --json list > "$TMP/demo.json"
python3 - "$TMP/demo.json" <<'PYEOF'
import json, sys
rows = json.load(open(sys.argv[1]))
assert len(rows) == 3, rows
assert {r["name"] for r in rows} == {"Jane Cooper", "Robert Chen", "Maria Santos"}, rows
print("ok: sample data imported (3 fictional prospects)")
PYEOF

echo "== error handling =="
expect_fail "bad stage rejected" $PY --db "$DB" stage --id 1 --stage maybe
expect_fail "unknown prospect rejected" $PY --db "$DB" pitch --id 99 --text "x"
expect_fail "bad date rejected" $PY --db "$DB" followup --id 1 --due 2026-13-40
expect_fail "ambiguous name rejected" $PY --db "$TMP/demo.db" pitch --name "a" --text "x"

echo
echo "ALL SMOKE TESTS PASSED"

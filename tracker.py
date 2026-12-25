#!/usr/bin/env python3
"""linkedin-outreach-tracker — track LinkedIn outreach like a small CRM.

A command-line tool that records prospects, connection requests,
pitches, replies, follow-ups and deal stages in a local SQLite
database. Standard library only — no third-party dependencies, so
anyone with Python 3 can run it.

This tool never talks to LinkedIn: it only records what you did,
by hand or from your own scripts. No scraping, no automation of
LinkedIn, no credentials stored anywhere.

Usage (global options come before the command):

    python3 tracker.py --db outreach.db add --name "Jane Cooper" \
        --role "Head of Marketing" --company "Acme Corp" \
        --url "https://www.linkedin.com/in/jane-cooper" \
        --source "LinkedIn search"
    python3 tracker.py list
    python3 tracker.py request --id 1 --note "Hi Jane, ..."
    python3 tracker.py pitch --id 1 --text "Hi Jane, I edit long-form ..."
    python3 tracker.py reply --id 1 --summary "Interested, wants rates" \
        --next-step "Send rates and a sample"
    python3 tracker.py followup --id 1 --due 2026-12-30
    python3 tracker.py due
    python3 tracker.py stage --id 1 --stage replied
    python3 tracker.py stats
    python3 tracker.py export --out ./csv
    python3 tracker.py --json stats
"""

import argparse
import csv
import json
import os
import sqlite3
import sys
from datetime import date

VERSION = "1.0.0"

STAGES = ["new", "connected", "pitched", "replied", "negotiating", "won", "lost"]

SCHEMA = """
CREATE TABLE IF NOT EXISTS prospects (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    role TEXT,
    company TEXT,
    linkedin_url TEXT,
    source TEXT,
    notes TEXT,
    stage TEXT NOT NULL DEFAULT 'new',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    prospect_id INTEGER NOT NULL REFERENCES prospects(id),
    date TEXT NOT NULL,
    with_note INTEGER NOT NULL DEFAULT 0,
    note TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS pitches (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    prospect_id INTEGER NOT NULL REFERENCES prospects(id),
    date TEXT NOT NULL,
    text TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS replies (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    prospect_id INTEGER NOT NULL REFERENCES prospects(id),
    date TEXT NOT NULL,
    summary TEXT NOT NULL,
    next_step TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS followups (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    prospect_id INTEGER NOT NULL REFERENCES prospects(id),
    due_date TEXT NOT NULL,
    note TEXT,
    done INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS stage_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    prospect_id INTEGER NOT NULL REFERENCES prospects(id),
    from_stage TEXT,
    to_stage TEXT NOT NULL,
    date TEXT NOT NULL,
    note TEXT
);
CREATE INDEX IF NOT EXISTS idx_followups_due ON followups(due_date, done);
CREATE INDEX IF NOT EXISTS idx_prospects_stage ON prospects(stage);
"""

# Tables that can be exported / imported as CSV, in dependency order.
TABLES = {
    "prospects": ["id", "name", "role", "company", "linkedin_url",
                  "source", "notes", "stage", "created_at", "updated_at"],
    "requests": ["id", "prospect_id", "date", "with_note", "note", "created_at"],
    "pitches": ["id", "prospect_id", "date", "text", "created_at"],
    "replies": ["id", "prospect_id", "date", "summary", "next_step", "created_at"],
    "followups": ["id", "prospect_id", "due_date", "note", "done", "created_at"],
    "stage_history": ["id", "prospect_id", "from_stage", "to_stage", "date", "note"],
}


def fail(message):
    """Print an error and exit non-zero (so scripts can detect failure)."""
    print("error: %s" % message, file=sys.stderr)
    sys.exit(1)


def today():
    return date.today().isoformat()


def valid_date(value, label):
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError:
        fail("%s must be a date like YYYY-MM-DD, got %r" % (label, value))


def connect(db_path):
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(SCHEMA)
    conn.commit()
    return conn


def resolve_prospect(conn, prospect_id, name):
    """Return a prospect row by --id, or by a unique --name match."""
    if prospect_id is not None:
        row = conn.execute(
            "SELECT * FROM prospects WHERE id = ?", (prospect_id,)
        ).fetchone()
        if row is None:
            fail("no prospect with id %s" % prospect_id)
        return row
    if name:
        rows = conn.execute(
            "SELECT * FROM prospects WHERE name LIKE ? ORDER BY id",
            ("%" + name + "%",),
        ).fetchall()
        if not rows:
            fail("no prospect matching name %r" % name)
        if len(rows) > 1:
            ids = ", ".join("#%d %s" % (r["id"], r["name"]) for r in rows)
            fail("name %r matches several prospects, use --id: %s" % (name, ids))
        return rows[0]
    fail("give --id or --name to pick a prospect")


def row_dict(row):
    return dict(row)


def emit(data, as_json):
    """Print data as JSON (for scripts) or as a plain table (for people)."""
    if as_json:
        print(json.dumps(data, indent=2, ensure_ascii=False))
        return
    if isinstance(data, dict):
        for key, value in data.items():
            print("%s: %s" % (key, value))
        return
    if isinstance(data, list):
        if not data:
            print("(none)")
            return
        if isinstance(data[0], dict):
            keys = list(data[0].keys())
            print(" | ".join(keys))
            for item in data:
                print(" | ".join(str(item.get(k, "")) for k in keys))
        else:
            for item in data:
                print(item)
        return
    print(data)


# ---------------------------------------------------------------- commands

def cmd_add(args, conn):
    now = today()
    cur = conn.execute(
        "INSERT INTO prospects (name, role, company, linkedin_url, source,"
        " notes, stage, created_at, updated_at)"
        " VALUES (?, ?, ?, ?, ?, ?, 'new', ?, ?)",
        (args.name, args.role, args.company, args.url, args.source,
         args.notes, now, now),
    )
    conn.commit()
    row = conn.execute(
        "SELECT * FROM prospects WHERE id = ?", (cur.lastrowid,)
    ).fetchone()
    emit({"added": row_dict(row)}, args.json)


def cmd_list(args, conn):
    query = "SELECT * FROM prospects"
    clauses, params = [], []
    if args.stage:
        if args.stage not in STAGES:
            fail("unknown stage %r (stages: %s)" % (args.stage, ", ".join(STAGES)))
        clauses.append("stage = ?")
        params.append(args.stage)
    if args.source:
        clauses.append("source = ?")
        params.append(args.source)
    if clauses:
        query += " WHERE " + " AND ".join(clauses)
    query += " ORDER BY id LIMIT ?"
    params.append(args.limit)
    rows = conn.execute(query, params).fetchall()
    emit([row_dict(r) for r in rows], args.json)


def cmd_show(args, conn):
    prospect = resolve_prospect(conn, args.id, args.name)
    pid = prospect["id"]
    data = {
        "prospect": row_dict(prospect),
        "requests": [row_dict(r) for r in conn.execute(
            "SELECT * FROM requests WHERE prospect_id = ? ORDER BY date", (pid,))],
        "pitches": [row_dict(r) for r in conn.execute(
            "SELECT * FROM pitches WHERE prospect_id = ? ORDER BY date", (pid,))],
        "replies": [row_dict(r) for r in conn.execute(
            "SELECT * FROM replies WHERE prospect_id = ? ORDER BY date", (pid,))],
        "followups": [row_dict(r) for r in conn.execute(
            "SELECT * FROM followups WHERE prospect_id = ? ORDER BY due_date", (pid,))],
        "stage_history": [row_dict(r) for r in conn.execute(
            "SELECT * FROM stage_history WHERE prospect_id = ? ORDER BY id", (pid,))],
    }
    if args.json:
        emit(data, True)
        return
    emit(data["prospect"], False)
    for section in ("requests", "pitches", "replies", "followups", "stage_history"):
        print("\n%s:" % section)
        emit(data[section], False)


def cmd_request(args, conn):
    prospect = resolve_prospect(conn, args.id, args.name)
    when = valid_date(args.date, "--date") if args.date else today()
    with_note = 1 if args.note else 0
    cur = conn.execute(
        "INSERT INTO requests (prospect_id, date, with_note, note, created_at)"
        " VALUES (?, ?, ?, ?, ?)",
        (prospect["id"], when, with_note, args.note, today()),
    )
    conn.commit()
    emit({"logged_request": {"id": cur.lastrowid, "prospect_id": prospect["id"],
                             "prospect": prospect["name"], "date": when,
                             "with_note": bool(with_note)}}, args.json)


def cmd_pitch(args, conn):
    prospect = resolve_prospect(conn, args.id, args.name)
    when = valid_date(args.date, "--date") if args.date else today()
    cur = conn.execute(
        "INSERT INTO pitches (prospect_id, date, text, created_at)"
        " VALUES (?, ?, ?, ?)",
        (prospect["id"], when, args.text, today()),
    )
    conn.commit()
    emit({"logged_pitch": {"id": cur.lastrowid, "prospect_id": prospect["id"],
                           "prospect": prospect["name"], "date": when}},
         args.json)


def cmd_reply(args, conn):
    prospect = resolve_prospect(conn, args.id, args.name)
    when = valid_date(args.date, "--date") if args.date else today()
    cur = conn.execute(
        "INSERT INTO replies (prospect_id, date, summary, next_step, created_at)"
        " VALUES (?, ?, ?, ?, ?)",
        (prospect["id"], when, args.summary, args.next_step, today()),
    )
    conn.commit()
    emit({"logged_reply": {"id": cur.lastrowid, "prospect_id": prospect["id"],
                           "prospect": prospect["name"], "date": when,
                           "summary": args.summary,
                           "next_step": args.next_step}}, args.json)


def cmd_followup(args, conn):
    prospect = resolve_prospect(conn, args.id, args.name)
    due = valid_date(args.due, "--due")
    cur = conn.execute(
        "INSERT INTO followups (prospect_id, due_date, note, done, created_at)"
        " VALUES (?, ?, ?, 0, ?)",
        (prospect["id"], due, args.note, today()),
    )
    conn.commit()
    emit({"followup": {"id": cur.lastrowid, "prospect_id": prospect["id"],
                       "prospect": prospect["name"], "due_date": due,
                       "note": args.note, "done": False}}, args.json)


def cmd_done(args, conn):
    row = conn.execute(
        "SELECT * FROM followups WHERE id = ?", (args.id,)
    ).fetchone()
    if row is None:
        fail("no follow-up with id %s" % args.id)
    conn.execute("UPDATE followups SET done = 1 WHERE id = ?", (args.id,))
    conn.commit()
    emit({"followup_done": {"id": args.id, "prospect_id": row["prospect_id"],
                            "due_date": row["due_date"]}}, args.json)


def cmd_due(args, conn):
    as_of = valid_date(args.as_of, "--as-of") if args.as_of else today()
    rows = conn.execute(
        "SELECT f.id, f.prospect_id, p.name AS prospect, f.due_date, f.note"
        " FROM followups f JOIN prospects p ON p.id = f.prospect_id"
        " WHERE f.done = 0 AND f.due_date <= ? ORDER BY f.due_date, f.id",
        (as_of,),
    ).fetchall()
    emit([row_dict(r) for r in rows], args.json)


def cmd_stage(args, conn):
    if args.stage not in STAGES:
        fail("unknown stage %r (stages: %s)" % (args.stage, ", ".join(STAGES)))
    prospect = resolve_prospect(conn, args.id, args.name)
    when = valid_date(args.date, "--date") if args.date else today()
    old = prospect["stage"]
    conn.execute(
        "INSERT INTO stage_history (prospect_id, from_stage, to_stage, date, note)"
        " VALUES (?, ?, ?, ?, ?)",
        (prospect["id"], old, args.stage, when, args.note),
    )
    conn.execute(
        "UPDATE prospects SET stage = ?, updated_at = ? WHERE id = ?",
        (args.stage, today(), prospect["id"]),
    )
    conn.commit()
    emit({"stage_changed": {"prospect_id": prospect["id"],
                            "prospect": prospect["name"],
                            "from": old, "to": args.stage}}, args.json)


def cmd_stats(args, conn):
    def count(sql, params=()):
        return conn.execute(sql, params).fetchone()[0]

    prospects = count("SELECT COUNT(*) FROM prospects")
    requests = count("SELECT COUNT(*) FROM requests")
    requests_with_note = count(
        "SELECT COUNT(*) FROM requests WHERE with_note = 1")
    pitches = count("SELECT COUNT(*) FROM pitches")
    replies = count("SELECT COUNT(*) FROM replies")
    won = count("SELECT COUNT(*) FROM prospects WHERE stage = 'won'")
    lost = count("SELECT COUNT(*) FROM prospects WHERE stage = 'lost'")
    followups_due = count(
        "SELECT COUNT(*) FROM followups WHERE done = 0 AND due_date <= ?",
        (today(),))
    by_stage = {
        r["stage"]: r["n"] for r in conn.execute(
            "SELECT stage, COUNT(*) AS n FROM prospects GROUP BY stage")
    }
    reply_rate = round(100.0 * replies / pitches, 1) if pitches else 0.0
    stats = {
        "prospects": prospects,
        "connection_requests": requests,
        "connection_requests_with_note": requests_with_note,
        "pitches_sent": pitches,
        "replies_received": replies,
        "reply_rate_percent": reply_rate,
        "deals_won": won,
        "deals_lost": lost,
        "followups_due": followups_due,
        "by_stage": by_stage,
    }
    emit(stats, args.json)


def cmd_export(args, conn):
    if args.out:
        os.makedirs(args.out, exist_ok=True)
        written = []
        for table, columns in TABLES.items():
            path = os.path.join(args.out, table + ".csv")
            _write_csv(conn, table, columns, path)
            written.append(path)
        emit({"exported": written}, args.json)
        return
    if not args.file:
        fail("export needs --file (one table) or --out (all tables)")
    if args.table not in TABLES:
        fail("unknown table %r (tables: %s)" % (args.table, ", ".join(TABLES)))
    _write_csv(conn, args.table, TABLES[args.table], args.file)
    emit({"exported": [args.file]}, args.json)


def _write_csv(conn, table, columns, path):
    rows = conn.execute(
        "SELECT %s FROM %s ORDER BY id" % (", ".join(columns), table)
    ).fetchall()
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(columns)
        for row in rows:
            writer.writerow([row[c] for c in columns])


def cmd_import(args, conn):
    if args.table not in TABLES:
        fail("unknown table %r (tables: %s)" % (args.table, ", ".join(TABLES)))
    columns = [c for c in TABLES[args.table] if c != "id"]
    inserted = 0
    with open(args.file, newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        missing = [c for c in columns if c not in (reader.fieldnames or [])]
        if missing:
            fail("CSV is missing columns: %s" % ", ".join(missing))
        for raw in reader:
            values = [raw.get(c) or None for c in columns]
            placeholders = ", ".join("?" * len(columns))
            conn.execute(
                "INSERT INTO %s (%s) VALUES (%s)"
                % (args.table, ", ".join(columns), placeholders), values)
            inserted += 1
    conn.commit()
    emit({"imported": {"table": args.table, "rows": inserted}}, args.json)


# ---------------------------------------------------------------- CLI setup

def build_parser():
    parser = argparse.ArgumentParser(
        prog="tracker.py",
        description="Track LinkedIn outreach like a small CRM "
                    "(local SQLite database, no LinkedIn connection).")
    parser.add_argument("--db", default="outreach.db",
                        help="SQLite database file (default: outreach.db)")
    parser.add_argument("--json", action="store_true",
                        help="print machine-readable JSON instead of tables")
    parser.add_argument("--version", action="version",
                        version="linkedin-outreach-tracker " + VERSION)
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("add", help="add a prospect")
    p.add_argument("--name", required=True)
    p.add_argument("--role")
    p.add_argument("--company")
    p.add_argument("--url")
    p.add_argument("--source")
    p.add_argument("--notes")

    p = sub.add_parser("list", help="list prospects")
    p.add_argument("--stage", help="filter by stage")
    p.add_argument("--source", help="filter by source")
    p.add_argument("--limit", type=int, default=50)

    p = sub.add_parser("show", help="show a prospect with full history")
    p.add_argument("--id", type=int)
    p.add_argument("--name")

    p = sub.add_parser("request", help="log a connection request")
    p.add_argument("--id", type=int)
    p.add_argument("--name")
    p.add_argument("--date", help="YYYY-MM-DD, default today")
    p.add_argument("--note", help="note sent with the request (optional)")

    p = sub.add_parser("pitch", help="log a pitch DM")
    p.add_argument("--id", type=int)
    p.add_argument("--name")
    p.add_argument("--date", help="YYYY-MM-DD, default today")
    p.add_argument("--text", required=True, help="the pitch message sent")

    p = sub.add_parser("reply", help="log a reply from a prospect")
    p.add_argument("--id", type=int)
    p.add_argument("--name")
    p.add_argument("--date", help="YYYY-MM-DD, default today")
    p.add_argument("--summary", required=True)
    p.add_argument("--next-step")

    p = sub.add_parser("followup", help="set a follow-up due date")
    p.add_argument("--id", type=int)
    p.add_argument("--name")
    p.add_argument("--due", required=True, help="YYYY-MM-DD")
    p.add_argument("--note")

    p = sub.add_parser("done", help="mark a follow-up done")
    p.add_argument("--id", type=int, required=True, help="follow-up id")

    p = sub.add_parser("due", help="list follow-ups due (today or overdue)")
    p.add_argument("--as-of", help="YYYY-MM-DD, default today")

    p = sub.add_parser("stage", help="change a prospect's deal stage")
    p.add_argument("--id", type=int)
    p.add_argument("--name")
    p.add_argument("--stage", required=True,
                   help="one of: " + ", ".join(STAGES))
    p.add_argument("--date", help="YYYY-MM-DD, default today")
    p.add_argument("--note")

    sub.add_parser("stats", help="show outreach statistics")

    p = sub.add_parser("export", help="export tables to CSV")
    p.add_argument("--table", help="one table to export")
    p.add_argument("--file", help="CSV file to write")
    p.add_argument("--out", help="directory to write every table into")

    p = sub.add_parser("import", help="import rows from a CSV file")
    p.add_argument("--table", required=True, help="table to import into")
    p.add_argument("--file", required=True, help="CSV file to read")

    return parser


COMMANDS = {
    "add": cmd_add,
    "list": cmd_list,
    "show": cmd_show,
    "request": cmd_request,
    "pitch": cmd_pitch,
    "reply": cmd_reply,
    "followup": cmd_followup,
    "done": cmd_done,
    "due": cmd_due,
    "stage": cmd_stage,
    "stats": cmd_stats,
    "export": cmd_export,
    "import": cmd_import,
}


def main(argv=None):
    args = build_parser().parse_args(argv)
    conn = connect(args.db)
    try:
        COMMANDS[args.command](args, conn)
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())

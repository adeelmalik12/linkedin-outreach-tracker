# LinkedIn Outreach Tracker

Track LinkedIn outreach like a small CRM — prospects, connection
requests, pitches, replies, follow-ups and deal stages — from the
command line, in a local SQLite database.

No accounts, no servers, no subscriptions. One Python file, standard
library only.

## What it is

A tracker for people who do LinkedIn outreach by hand: freelancers,
founders, salespeople, job hunters. You log what you did; the tool
remembers it, reminds you who needs a follow-up, and tells you your
numbers (reply rate, deals won).

## What it is not

- It does **not** connect to LinkedIn, send messages, or automate
  anything on LinkedIn. Every entry is logged by you (or by a script
  you write around it). No scraping, no credentials.
- It is not a replacement for a full CRM. It is deliberately small:
  one file, one database, plain CSV in and out.

## Requirements

- Python 3.8 or newer. No third-party packages.

## Quickstart

```bash
git clone https://github.com/adeelmalik12/linkedin-outreach-tracker.git
cd linkedin-outreach-tracker
python3 tracker.py --help
```

The database file (`outreach.db` by default) is created on first use.
Point `--db` at another file to keep separate books, e.g. one per
client or per quarter.

## Usage

Global options come before the command: `--db` picks the database
file, `--json` prints machine-readable JSON instead of tables (so
scripts and other tools can use it).

### Add a prospect

```bash
python3 tracker.py add --name "Jane Cooper" --role "Head of Marketing" \
  --company "Acme Corp" --url "https://www.linkedin.com/in/jane-cooper" \
  --source "LinkedIn search" --notes "Runs a weekly podcast"
```

### List prospects

```bash
python3 tracker.py list
python3 tracker.py list --stage pitched
python3 tracker.py list --source "LinkedIn search" --limit 20
```

### Log a connection request

```bash
python3 tracker.py request --id 1 --note "Hi Jane, loved your post on retention."
# without a note:
python3 tracker.py request --id 1
```

### Log a pitch, a reply, and a stage change

```bash
python3 tracker.py pitch --id 1 --text "Hi Jane, I edit long-form and Shorts for creators — want a sample cut?"
python3 tracker.py reply --id 1 --summary "Interested, asked for rates" --next-step "Send rates and a sample clip"
python3 tracker.py stage --id 1 --stage replied
```

Deal stages: `new`, `connected`, `pitched`, `replied`, `negotiating`,
`won`, `lost`. Every stage change is recorded with its date, so you
can see how a prospect moved through the pipeline.

### Follow-ups

```bash
python3 tracker.py followup --id 1 --due 2026-12-30 --note "Send the sample cut"
python3 tracker.py due            # due today or overdue
python3 tracker.py done --id 1    # mark a follow-up done
```

### See everything about one prospect

```bash
python3 tracker.py show --id 1
```

### Stats

```bash
python3 tracker.py stats
python3 tracker.py --json stats
```

Example output:

```
prospects: 12
connection_requests: 9
connection_requests_with_note: 6
pitches_sent: 7
replies_received: 3
reply_rate_percent: 42.9
deals_won: 1
deals_lost: 0
followups_due: 2
by_stage: {'new': 3, 'connected': 2, 'pitched': 3, 'replied': 2, 'negotiating': 1, 'won': 1}
```

Reply rate is replies received divided by pitches sent.

### CSV export and import

```bash
python3 tracker.py export --out ./csv        # every table, one file each
python3 tracker.py export --table prospects --file prospects.csv
python3 tracker.py import --table prospects --file prospects.csv
```

The import file needs a header row with the table's column names
(the `id` column is ignored — new rows get fresh ids).

## Sample data

`sample_data/prospects.csv` holds three fictional prospects you can
import to try the tool:

```bash
python3 tracker.py --db demo.db import --table prospects --file sample_data/prospects.csv
python3 tracker.py --db demo.db list
```

All names, companies and URLs in the sample data are invented.

## Scripting

Every command works non-interactively, and `--json` makes the output
easy to parse:

```bash
python3 tracker.py --db outreach.db --json due
python3 tracker.py --db outreach.db --json list --stage negotiating
```

Exit code is `0` on success and `1` on errors (unknown prospect,
bad date, bad stage), so it plays well with shell scripts and cron.

## Data model

- `prospects` — name, role, company, LinkedIn URL, source, notes, stage
- `requests` — connection requests: date, with/without a note
- `pitches` — pitch DMs: date, full text
- `replies` — replies: date, summary, next step
- `followups` — due date, note, done flag
- `stage_history` — every stage change with its date

## Scope and honesty note

This is a small personal tool, built and used by its author. It has
no users to report, no hosted service, and no claims beyond what the
code does. If you use it and it helps, a star on GitHub is the
kindest feedback; if it doesn't, issues and pull requests are
welcome.

## License

MIT — see [LICENSE](LICENSE).

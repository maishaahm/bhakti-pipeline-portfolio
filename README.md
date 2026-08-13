# Data Pipeline for Bhakti Wellness

An automated ETL pipeline that ingests manual data exports from a practice
management system (Jane.app) with no API access, cleans and classifies 
data across multiple business units, and loads it into a
Postgres warehouse for dashboarding — built for a client with no
in-house data or engineering team to maintain it after handoff.

## Business Impact

- Replaces a fully manual reporting process for a multi-location health and
  wellness practice
- Processes ~700 transactions/month across **4 distinct business units**
  operating under one practice management system
- Backfills and reconciles **8 years of historical data** with a schema
  that has drifted over time (tax categories, service offerings)
- Designed so a **non-technical staff member's only ongoing task is
  exporting a file and dropping it in a folder** — everything downstream is
  automatic

## Architecture

```mermaid
flowchart TD
    A[Jane.app<br/>Staff exports XLSX manually — no API available] --> B[Google Drive folder<br/>Staff drops file]
    B --> C[watch_and_load.py<br/>Polls Drive, downloads new files]
    C --> D[Cleaning & Classification<br/>pandas: trim, dedupe, categorize]
    D --> E[(Postgres — raw_transactions<br/>Lossless copy of source)]
    D --> F[(Postgres — clean_transactions<br/>Standardized, deduped, classified)]
    F --> G[Looker Studio Dashboard<br/>dashboard_reader role, read-only]
    C -.on failure.-> H[Failure logged / alert]
    C --> I[(processed_files<br/>Tracks completed loads)]
```

Only the first two steps involve a human. Everything from file download
onward runs unattended on a schedule.

## Tech Stack

| Layer | Choice | Why |
|---|---|---|
| Source | Jane.app manual export (XLSX) | No API available on the client's plan |
| Landing | Google Drive + service account | Familiar for non-technical staff; no billing account required |
| Compute | Python (pandas) | Flexible cleaning logic; easy to reason about and hand off |
| Warehouse | Postgres (Supabase) | Serverless-adjacent, generous free tier, real SQL — evaluated against BigQuery and Databricks and found to be a better fit at this data volume (~65K rows total) |
| Dashboard | Looker Studio | Free, native Postgres connector, no licensing dependency |
| Automation | Scheduled polling (cron / GitHub Actions) | Simpler and more maintainable than Drive push-notification webhooks for a file that changes at most daily |

## Repo Structure

```
.
├── watch_and_load.py       # Main pipeline: detects, cleans, and loads new exports
├── requirements.txt
├── .env.example             # Template for required environment variables
├── sql/
│   ├── 01_create_roles.sql  # Least-privilege DB roles (pipeline vs. dashboard)
│   ├── 02_create_tables.sql # Warehouse schema
│   └── 03_security.sql      # Row-Level Security policies
├── tests/
    └── test_categorization.py
```

## Data Model

**`raw_transactions`** — an unmodified, append-only copy of every row ever
exported. Variable/rate-era-specific fields (e.g., tax columns that differ
across years) are captured into a `JSONB` column rather than hardcoded, so
schema drift in the source system doesn't require a migration.

**`clean_transactions`** — the presentation layer the dashboard reads from.
Deduplicated on a natural business key via `INSERT ... ON CONFLICT DO
NOTHING`, with several derived fields:

- `visit_category` — classifies free-text service names into ~14
  categories (e.g., Neurofeedback, Consult, Retail/Equipment), derived from
  pattern-matching against every distinct value seen in real exports
- `business_unit` — the source system tracks four legally/operationally
  distinct businesses under one export; this field disaggregates them
- `counts_as_visit` — a boolean specifically scoped to what the client's
  KPI definitions consider a billable clinical visit, excluding no-shows,
  internal meetings, and non-visit revenue (rentals, retail, packages)
- `is_package` — flags prepaid bundle sales, which require different
  revenue-recognition handling than single-session transactions

**`processed_files`** — tracks which source files have already been
ingested (by Drive file ID), so the pipeline can run repeatedly on a
schedule without reprocessing or duplicating data.

## Setup

1. Clone the repo and install dependencies:
   ```bash
   python3 -m venv venv
   source venv/bin/activate
   pip install -r requirements.txt
   ```
2. Copy `.env.example` to `.env` and fill in real values (database
   connection string, Drive folder ID, service account key path).
3. Run the SQL files in `sql/` (in order) against a fresh Postgres
   database to create the schema and roles.
4. Set up a Google Cloud service account with Drive API read access, and
   share your landing folder with its email address.
5. Run:
   ```bash
   python3 watch_and_load.py
   ```

## Testing

```bash
python3 -m pytest tests/
```

Unit tests validate the classification logic (`categorize_item`,
`determine_business_unit`) against a fixed set of known real-world inputs
observed in production exports.

## Known Limitations

- **Revenue recognition for prepaid packages** is flagged but not fully
  modeled — proper accrual accounting would require linking each package
  sale to the individual future visits that draw down against it, which
  isn't derivable from a transaction export alone.
- **A small number of source categories remain unconfirmed** with the
  business (e.g., two ambiguous income-category values default to a
  best-guess business unit pending client sign-off).
- **File detection is poll-based**, not real-time — acceptable given
  source data is updated at most daily, but worth noting as a deliberate
  trade-off, not an oversight.
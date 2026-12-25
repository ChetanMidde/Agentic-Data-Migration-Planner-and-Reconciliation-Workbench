# DataFlow AI

DataFlow AI moves customer records from an old system into a new one, safely. An AI planner studies the old data and proposes how each field should be converted. A person reviews and approves that plan. Only then does the app move the data, check the result, and keep the option to undo it.

It runs on your own computer: a FastAPI and SQLite backend with a React and TypeScript interface.

**Contents:** [The problem](#the-problem) · [How a migration works](#how-a-migration-works) · [One record, start to finish](#one-record-start-to-finish) · [Setup](#setup) · [Try it](#try-it) · [The ten pages](#the-ten-pages) · [Data](#data) · [Planners](#planners) · [Safety rules](#safety-rules) · [Architecture](#architecture) · [API](#api) · [Put it online](#put-it-online) · [Tests](#tests) · [Troubleshooting](#troubleshooting) · [Limits](#limits)

## The problem

Two systems rarely store the same customer in the same way. The old one may keep a full name in one column, dates as `01/31/2017` and ages as text. The new one wants separate first and last names, dates as `2017-01-31` and ages as numbers. Some old records are also incomplete, wrong or repeated.

Converting this by hand is slow, and a script nobody reviewed can damage the new system. DataFlow AI splits the work:

| Who | Does what | Cannot do |
|---|---|---|
| **Planner** (AI or rule-based) | Inspects the data and proposes a plan | Write data or run code |
| **Person** | Reviews, edits and approves one exact version of the plan | Skip approval |
| **Engine** (ordinary, predictable code) | Converts, checks and moves the records | Depart from the approved plan |

## How a migration works

```mermaid
flowchart LR
    A[Choose data] --> B[Generate plan]
    B --> C[Review and edit]
    C --> D{Approve?}
    D -- No --> C
    D -- Yes --> E[Dry run]
    E --> F[Execute]
    F -- Stopped early --> G[Retry]
    G --> F
    F --> H[Reconcile]
    H -.-> I[Roll back if needed]
```

1. **Choose data.** Use a supplied sample or upload a CSV file.
2. **Generate a plan.** The planner decides where each target field comes from and which conversions it needs. It also lists risks and asks questions the data cannot answer.
3. **Review and edit.** Every saved change creates a new version. Older versions are kept.
4. **Approve.** Approval covers one exact version. Any later change needs a new approval.
5. **Dry run.** An optional rehearsal over every record that writes nothing to the target.
6. **Execute.** Valid records are inserted in batches of 50. Invalid ones go to *quarantine* with the reason.
7. **Retry.** If a run stops partway, a retry continues without inserting anything twice.
8. **Reconcile.** The app works out what the target should contain and compares it with what is really there.
9. **Roll back.** Removes only the rows this migration inserted.

## One record, start to finish

This is record `SRC-0005` from the default sample, using the rule-based plan:

| Source column | Source value | Conversion | Target field | Result |
|---|---|---|---|---|
| `cust_id` | `10005` (text) | Trim, string to integer | `customer_id` | `10005` (number) |
| `full_name` | `"  Rohan Ali "` | Trim, split (first) | `first_name` | `Rohan` |
| `full_name` | `"  Rohan Ali "` | Trim, split (last) | `last_name` | `Ali` |
| `email_addr` | `" Rohan.Ali.10005@Example.com "` | Trim, lowercase | `email` | `rohan.ali.10005@example.com` |
| `signup_dt` | `01/31/2017` | Trim, date format | `signup_date` | `2017-01-31` |
| *(none)* | | Default value | `customer_segment` | `standard` |

Other records cannot be converted. `SRC-0023` has the age `forty`, which is not a whole number, so it is quarantined with the field, the value and the conversion step that failed.

## Setup

You need Python 3.11 or later and Node.js 22.12 or later. The commands are for Windows PowerShell; on macOS or Linux use `python3 -m venv .venv`, `.venv/bin/python` and `cp`.

**Terminal 1, backend**

```powershell
cd backend
py -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
Copy-Item .env.example .env
.venv\Scripts\python -m uvicorn app.main:app --port 8000
```

**Terminal 2, frontend**

```powershell
cd frontend
npm install
npm run dev
```

Open http://localhost:5173. The database is created and filled on first start.

### Settings

All settings are optional and go in `backend/.env`. Restart the backend after a change.

| Setting | Purpose |
|---|---|
| `GEMINI_API_KEY` | Enables the Gemini planner. Create a key in [Google AI Studio](https://aistudio.google.com/apikey). |
| `GEMINI_MODEL` | Main Gemini model |
| `GEMINI_FALLBACK_MODELS` | Models to try, in order, when the main one is unavailable |
| `OPENAI_API_KEY` | Enables the ChatGPT planner. Create a key on the [OpenAI platform](https://platform.openai.com/api-keys). API credit is separate from ChatGPT Plus. |
| `OPENAI_MODEL` | OpenAI model |
| `DATAFLOW_DB_PATH` | Database location |
| `CORS_ORIGINS` | Needed only if the interface is served from another address |
| `APP_PASSWORD` | Asks every visitor for this password. Leave blank on your own machine. |

`.env` holds secret keys. It is listed in `.gitignore`; do not share it or commit it. Without any key, the app works fully with the rule-based planner.

## Try it

This uses the default sample, `legacy_customers`, and the rule-based planner.

1. **New migration**: give it a name.
2. **Mapping workbench**: choose *Rule-based planner* and select *Generate plan*. Read the mappings, risks and questions. To see versioning, change something and save it as version 2.
3. **Approval center**: approve the current version.
4. **Dry run**: 274 records are accepted and 26 rejected, 8 of them duplicates. Nothing is written to the target.
5. **Execution**: in the confirmation, set *Failure test* to stop after 100 records. The run fails partway and keeps its finished batches.
6. **Retry**: finished records are skipped and the rest are inserted, 274 in total.
7. **Reconciliation**: all checks pass. To see a mismatch, change a target row and run it again:
   ```powershell
   cd backend
   .venv\Scripts\python -c "import sqlite3; c = sqlite3.connect('data/dataflow.db'); c.execute('UPDATE target_customers SET first_name = ? WHERE customer_id = 10001', ('Changed',)); c.commit()"
   ```
8. **Audit and rollback**: roll back. The original 12 target rows remain.

To start over, stop the backend and run the command below in `backend`. **It deletes all migrations, uploads and history.**

```powershell
.venv\Scripts\python -m app.seed --reset
```

## The ten pages

| Page | What it is for |
|---|---|
| **Dashboard** | Migrations at a glance, and what needs attention |
| **Schema inspector** | Choose or upload source data; compare source and target fields |
| **Mapping workbench** | Generate a plan, edit mappings, answer questions, see each planner step |
| **Plan versions** | Every version of the plan, and what changed |
| **Approval center** | Approve or reject the current version |
| **Dry run** | Rehearse the migration and inspect each record |
| **Execution** | Run or retry the migration and follow each attempt |
| **Reconciliation** | Compare the expected and actual target data |
| **Quarantine** | Rejected records, filtered by type of error |
| **Audit and rollback** | Who did what and when; undo a migration |

Planning runs in a small pop-up, so the other pages stay usable meanwhile. One plan is generated at a time. If you save an edit to the same plan first, your version is kept and the generated one is discarded.

## Data

### Target

The target is always the `customers` table. It starts with 12 rows, so collisions with existing customers can be demonstrated.

| Field | Type | Required | Rule |
|---|---|---|---|
| `customer_id` | integer | Yes | Unique, at least 1 |
| `first_name`, `last_name` | text | Yes | Up to 80 characters |
| `email` | text | Yes | Unique, valid address |
| `phone` | text | No | Up to 40 characters |
| `age` | integer | No | 0 to 130 |
| `signup_date` | date | Yes | `YYYY-MM-DD` |
| `country_code` | text | Yes | Two uppercase letters |
| `postal_code` | text | No | Up to 12 characters |
| `status` | text | Yes | `active`, `inactive` or `pending` |
| `loyalty_points` | integer | No | 0 or more |
| `customer_segment` | text | Yes | `standard`, `premium` or `enterprise` |

### Samples

Choose one under *Source dataset* in **Schema inspector**, then create a migration. All data is synthetic, with deliberate defects.

| Sample | Records | Accepted | Rejected | Format |
|---|---|---|---|---|
| `legacy_customers` (default) | 300 | 274 | 26 | Full name in one column, MM/DD/YYYY dates |
| `online_store_customers.csv` | 120 | 114 | 6 | Comma, full name in one column, YYYY-MM-DD dates |
| `bank_customers.csv` | 150 | 142 | 8 | Semicolon, separate name columns, DD/MM/YYYY dates |
| `gym_members.csv` | 80 | 76 | 4 | `\|` separator, YYYYMMDD dates |
| `hotel_guests.csv` | 100 | 95 | 5 | Tab, DD-MM-YYYY dates |
| `telecom_subscribers.csv` | 200 | 191 | 9 | Comma, MM/DD/YYYY dates, many blank reward points |

The counts are for the rule-based plan, unedited. The five CSV files are in `backend/data/samples/`. Valid records do not collide across samples, so you can migrate all of them into the same target.

### Your own data

In **Schema inspector**, select *Upload CSV*. The file needs a header row; column names, column order and extra columns are up to you.

- Limits: 1,000 records, 50 columns and 5 MB. Comma, semicolon, tab and `|` separators work, in UTF-8 or Windows encoding.
- Every column is read as text, so values such as `01234` keep their leading zeros.
- An optional `source_record_id` column identifies records. Without it, records are numbered `ROW-0001` onwards.
- New migrations use the selected dataset. Existing migrations keep the one they started with.
- The data must describe customers. If the rule-based planner does not recognise a required column, map it by hand in the workbench.

## Planners

| | ChatGPT agent | Gemini agent | Rule-based planner |
|---|---|---|---|
| Is it AI? | Yes | Yes | No |
| Needs a key | `OPENAI_API_KEY` | `GEMINI_API_KEY` | No |
| Method | Calls the tools below in a loop | Same loop and tools | Matches field names and profiles the data |
| Uses your answers to questions | Yes | Yes | No |
| Sends data outside | To OpenAI | To Google | No |

The workbench preselects ChatGPT if its key is set, then Gemini, then the rule-based planner. You can choose another each time.

**Privacy:** the AI planners send column names, sample records and example values to OpenAI or Google. For confidential data, use the rule-based planner, which runs locally.

### What the AI can do

The AI never receives direct access to the database. It can only ask for these seven tools:

| Tool | Purpose |
|---|---|
| `inspect_source_schema`, `inspect_target_schema` | Read the field definitions |
| `sample_source_records` | Read a few source records |
| `profile_source_field` | Count blanks, formats and distinct values in one field |
| `list_transformations` | List the allowed conversions |
| `validate_mappings` | Check a draft plan for errors |
| `submit_plan` | Hand in the plan for human review |

None of them can write to the target or run code. Every call is shown under *Planner activity*.

### The nine conversions

A plan can use only these. The backend refuses anything else, whether it comes from a person or the AI.

| Conversion | Example |
|---|---|
| Direct copy | `abc` → `abc` |
| String to integer | `"42"` → `42` |
| Integer to string | `28289` → `"28289"` |
| Split full name | `Rohan Ali` → `Rohan` or `Ali` |
| Trim whitespace | `" x "` → `"x"` |
| Uppercase | `ca` → `CA` |
| Lowercase | `Active` → `active` |
| Default value | blank → `0` |
| Date format conversion | `01/31/2017` → `2017-01-31` |

### When a service is unavailable

The app waits and retries when an AI service is overloaded. Gemini then tries its fallback models, and the plan records which model wrote it. If that fails too, the app shows the error. It never switches to a different planner by itself.

## Safety rules

- **Approval is exact.** Saved plan versions cannot be changed. An approval stores the version and a SHA-256 fingerprint of its content. Dry run and execution check that the version is current, approved and unaltered.
- **Dry runs do not touch the target.** The app takes a checksum of the target before and after to prove it.
- **The rehearsal matches the real run.** Dry run, execution and reconciliation use the same conversion and validation function.
- **Batches are all or nothing.** Target rows, quarantine entries and progress for a batch are saved together or not at all.
- **Nothing is inserted twice.** A ledger allows each source record once per migration, so retries skip finished records.
- **Duplicates are caught.** The first valid record with a customer ID or email wins. Later ones, and any already in the target, are quarantined.
- **Reconciliation checks contents, not just counts.** It compares every field of every inserted row with what the approved plan produces.
- **Rollback is limited.** It deletes only rows in that migration's ledger, and stops if any other row would change. The migration is then closed; create a new one to run again.
- **Crashes are recoverable.** If the server stops during a run, the run is marked interrupted at the next start and can be retried.
- **Actions are recorded.** Plans, approvals, runs, retries and rollbacks go into the audit history with a name and time.

## Architecture

```mermaid
flowchart TB
    UI["React interface<br/>localhost:5173"] -->|/api| API["FastAPI backend<br/>localhost:8000"]
    API --> P["Planner<br/>ChatGPT, Gemini or rules"]
    API --> E["Migration engine"]
    P --> T["Seven read-and-plan tools"]
    P -.->|AI planners only| X["OpenAI or Google"]
    T --> DB[("SQLite")]
    E --> DB
```

| Part | Technology |
|---|---|
| Interface | React 19, TypeScript, Tailwind CSS, shadcn/ui, Recharts, Vite |
| Backend | Python, FastAPI, Pydantic |
| Database | SQLite, one local file holding source, target and history |
| AI | OpenAI Responses API, Google Gen AI SDK |

### Folders

```text
backend/
  app/
    main.py          API routes
    db.py            SQLite tables, transactions, audit log
    catalog.py       Default source and target field definitions
    schemas.py       Shapes of requests and plans
    datasets.py      CSV upload, active dataset, dataset of each migration
    samples.py       The five extra samples and their generator
    transforms.py    The nine conversions
    engine.py        Plan checks, record conversion and validation
    plans.py         Versions, approvals and the check before execution
    execution.py     Dry run, execution, reconciliation, rollback
    seed.py          Loading and resetting data
    config.py        Settings from .env
    web.py           Password check and serving the built interface
    agent/           Tools, ChatGPT and Gemini loops, rule-based planner
  data/              CSV files; the database is created here
  tests/
frontend/
  src/
    pages/           The ten pages
    components/      Shared parts, including the planning pop-up; ui/ holds shadcn/ui
    lib/             API client, shared state, background planning
Dockerfile           Builds the interface and backend into one service
render.yaml          Settings for hosting on Render
```

### Migration statuses

| Status | Meaning |
|---|---|
| Draft | No plan yet |
| Awaiting approval | The current version needs a decision |
| Approved | Ready for a dry run or execution |
| Rejected | Edit the plan or generate a new one |
| Running | Execution in progress |
| Partially executed | A run stopped early; retry or roll back |
| Completed | All records were inserted or quarantined |
| Rolled back | Undone and closed |

## API

Interactive documentation is at http://localhost:8000/docs while the backend runs. The main routes, with `{id}` as the migration number:

| Route | Purpose |
|---|---|
| `GET /api/sources`, `POST /api/sources`, `POST /api/sources/select` | List, upload and choose source data |
| `POST /api/migrations` | Create a migration |
| `POST /api/migrations/{id}/propose` | Generate a plan |
| `POST /api/migrations/{id}/versions` | Save an edited plan |
| `POST /api/migrations/{id}/decision` | Approve or reject |
| `POST /api/migrations/{id}/dry-run` | Rehearse |
| `POST /api/migrations/{id}/execute` | Run or retry |
| `GET /api/migrations/{id}/quarantine` | Rejected records |
| `POST /api/migrations/{id}/reconcile` | Compare expected and actual data |
| `POST /api/migrations/{id}/rollback` | Undo |
| `GET /api/history` | Audit history |

## Put it online

The included `render.yaml` runs the interface and backend as one service on [Render](https://render.com)'s free plan.

1. Sign in to Render with GitHub.
2. Select **New**, then **Blueprint**, and choose this repository.
3. Enter an `APP_PASSWORD`. Use a long one; the app will not start online without it. The API keys are optional.
4. Apply the blueprint and open the address Render gives you. The browser asks for a user name and password: enter any user name and your password.

Things to know about the free plan:

- **Data is temporary.** Migrations, uploads and history are lost whenever the service restarts, redeploys or sleeps. The samples are loaded again each time. Keeping data needs a paid service with a disk and `DATAFLOW_DB_PATH` pointing to it.
- **It sleeps** after 15 minutes without visitors. The next visit takes about a minute.
- **Everyone shares one workspace and one password.** Do not upload real customer data. If you add an API key, visitors with the password use your quota.

## Tests

```powershell
cd backend
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest
```

The tests use temporary databases and scripted AI replies, so they need no key or network and do not touch your data.

| Requirement | Test |
|---|---|
| Valid record migration | `test_valid_records_are_migrated` |
| Missing fields, invalid types, duplicates | `test_defects_are_quarantined_with_evidence` |
| Unsupported transformations | `test_unsupported_transformation_is_rejected` |
| Unapproved execution | `test_execution_requires_approval_of_the_exact_version` |
| Dry run writes nothing | `test_dry_run_never_writes_to_the_target` |
| Retry | `test_retry_after_completion_inserts_nothing` |
| Partial execution recovery | `test_partial_execution_recovers_to_the_same_result` |
| Reconciliation mismatch | `test_reconciliation_detects_changed_and_deleted_rows` |
| Rollback | `test_rollback_restores_the_original_target` |
| Uploaded CSV, end to end | `test_uploaded_file_is_planned_migrated_reconciled_and_rolled_back` |
| Each sample, end to end | `test_sample_runs_the_whole_workflow` |

To check the interface, run `npm run lint` and `npm run build` in `frontend`.

## Troubleshooting

| Problem | What to do |
|---|---|
| "Cannot reach the server" or "The server is unavailable" | Start the backend and keep its terminal open. |
| Port 5173 or 8000 is already in use | The app may already be running. Close the other copy first. |
| *Generate plan* is greyed out | The chosen planner has no key, or another plan is being generated. |
| "The OpenAI account has no API credit" | Add API credit, or use another planner. |
| Gemini is slow or unavailable | Planning can take a few minutes when Google is busy. Try again later, or use the rule-based planner. |
| A plan cannot be approved | Fix the errors marked in the workbench, usually a required field with no mapping. |
| Every record is rejected as a duplicate | Those customers are already in the target. Choose other data, or roll back the migration that added them. |

## Limits

- One source dataset at a time, with up to 1,000 records.
- One fixed target table. The app does not connect to production or cloud databases.
- Only the nine conversions above; no custom code.
- There are no user accounts. *Acting as* is a name typed by the user, recorded for the audit history but not verified. `APP_PASSWORD` is one shared password for everyone.

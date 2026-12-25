# DataFlow AI

DataFlow AI moves customer records from an old system into a new one, safely. A planner, using a small model trained inside this project, studies the old data and proposes how each field should be converted. A person reviews and approves that plan. Only then does the app move the data, check the result, and keep the option to undo it.

It runs on your own computer: a FastAPI and SQLite backend with a React and TypeScript interface. It uses no outside services, API keys or passwords, and your data is never sent anywhere.

**Contents:** [The problem](#the-problem) · [How a migration works](#how-a-migration-works) · [One record, start to finish](#one-record-start-to-finish) · [Setup](#setup) · [Try it](#try-it) · [The ten pages](#the-ten-pages) · [Data](#data) · [Planners](#planners) · [Safety rules](#safety-rules) · [Architecture](#architecture) · [API](#api) · [Put it online](#put-it-online) · [Tests](#tests) · [Troubleshooting](#troubleshooting) · [Limits](#limits)

## The problem

Two systems rarely store the same customer in the same way. The old one may keep a full name in one column, dates as `01/31/2017` and ages as text. The new one wants separate first and last names, dates as `2017-01-31` and ages as numbers. Some old records are also incomplete, wrong or repeated.

Converting this by hand is slow, and a script nobody reviewed can damage the new system. DataFlow AI splits the work:

| Who | Does what | Cannot do |
|---|---|---|
| **Planner** (trained model or fixed rules) | Inspects the data and proposes a plan | Write data or run code |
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

This is record `SRC-0005` from the default sample, using an unedited plan. Only some of its fields are shown:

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

You need Git, Python 3.11 or later and Node.js 22.12 or later. An internet connection is needed only to download the project and its packages.

The commands are for Windows PowerShell. On macOS or Linux, use `python3` instead of `py`, and `.venv/bin/python` instead of `.venv\Scripts\python`.

**Download the project**

```powershell
git clone https://github.com/ChetanMidde/Agentic-Data-Migration-Planner-and-Reconciliation-Workbench.git
cd Agentic-Data-Migration-Planner-and-Reconciliation-Workbench
```

Open two terminals in this folder.

**Terminal 1, backend**

```powershell
cd backend
py -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m uvicorn app.main:app --port 8000
```

**Terminal 2, frontend**

```powershell
cd frontend
npm install
npm run dev
```

Keep both terminals open and go to http://localhost:5173. The database is created and filled on first start. To stop the app, press Ctrl+C in each terminal.

### Settings

Nothing needs to be configured. Two optional environment variables exist:

| Variable | Purpose |
|---|---|
| `DATAFLOW_DB_PATH` | Stores the database somewhere other than `backend/data/dataflow.db` |
| `CORS_ORIGINS` | Needed only if the interface is served from another address |

## Try it

This uses the default sample, `legacy_customers`.

1. **New migration**: give it a name.
2. **Mapping workbench**: keep *Trained model* selected and choose *Generate plan*. Read the mappings, risks and questions. To see versioning, change something and save it as version 2.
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

The counts are for an unedited plan and are the same for both planners. The five CSV files are in `backend/data/samples/`. Valid records do not collide across samples, so you can migrate all of them into the same target.

### Your own data

In **Schema inspector**, select *Upload CSV*. The file needs a header row; column names, column order and extra columns are up to you.

- Limits: 1,000 records, 50 columns and 5 MB. Comma, semicolon, tab and `|` separators work, in UTF-8 or Windows encoding.
- Every column is read as text, so values such as `01234` keep their leading zeros.
- An optional `source_record_id` column identifies records. Without it, records are numbered `ROW-0001` onwards.
- New migrations use the selected dataset. Existing migrations keep the one they started with.
- The data must describe customers. If the planner does not recognise a required column, map it by hand in the workbench.

## Planners

Both planners run on your computer and need no key or internet connection.

| | Trained model (default) | Rule-based planner |
|---|---|---|
| Recognises a column by | Its name **and** its values | A fixed list of known names |
| Handles names it has not seen | Often, for example `Patron Ref` or `Column7` full of emails | No |
| Says how sure it is | Yes, and it asks you when it is below 90% | No |

After the columns are recognised, both use the same rules to choose conversions, count problems and write the risks and questions.

### How the trained model works

It is a small text classifier (softmax regression), not a chatbot. It cannot hold a conversation or invent instructions.

1. **Training data**: `backend/app/agent/training.py` generates thousands of example columns. It writes known names in many styles (`custNo`, `CUSTOMER_NUMBER`, `client-id`) and fills them with typical values.
2. **Learning**: it learns which name fragments and value patterns, such as an `@` or a two-letter code, point to each field. It also learns look-alikes to ignore, such as date of birth.
3. **Saved file**: the result is `backend/app/agent/column_model.json`, a plain file of numbers included in the project.
4. **Use**: for each source column, it gives a probability for every target field. The best matches above 50% go into the plan, for a person to review.

It chose the right field for 96.6% of 900 generated test columns whose names were left out of training. Real files can be messier, so always review the plan.

To train it again after changing the examples (takes a few seconds):

```powershell
cd backend
.venv\Scripts\python -m app.agent.training
```

### What a planner can do

A planner has no direct access to the database. It uses only these seven tools, and every call is shown under *Planner activity*:

| Tool | Purpose |
|---|---|
| `inspect_source_schema`, `inspect_target_schema` | Read the field definitions |
| `sample_source_records` | Read up to 20 source records |
| `profile_source_field` | Count blanks, formats and distinct values in one field |
| `list_transformations` | List the allowed conversions |
| `validate_mappings` | Check a draft plan for errors |
| `submit_plan` | Hand in the plan for human review |

None of them can write to the target or run code.

### The nine conversions

A plan can use only these. The backend refuses anything else, whether it comes from a person or a planner.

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
    API --> P["Planner<br/>trained model or rules"]
    API --> E["Migration engine"]
    P --> T["Seven read-and-plan tools"]
    T --> DB[("SQLite")]
    E --> DB
```

| Part | Technology |
|---|---|
| Interface | React 19, TypeScript, Tailwind CSS, shadcn/ui, Recharts, Vite |
| Backend | Python, FastAPI, Pydantic |
| Database | SQLite, one local file holding source, target and history |
| Trained model | Plain Python, no machine-learning library or outside service |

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
    config.py        File locations and limits
    web.py           Serves the built interface
    agent/
      service.py         Runs a planner and saves its plan
      tools.py           The seven tools a planner may use
      model.py           Recognises columns with the trained model
      column_model.json  The trained model
      training.py        Trains the model and measures its accuracy
      rules.py           Name list, conversions, risks and questions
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

The included `render.yaml` runs the interface and backend as one service on [Render](https://render.com)'s free plan. No settings are needed.

1. Sign in to Render with GitHub.
2. Select **New**, then **Blueprint**, and choose this repository.
3. Apply the blueprint and open the address Render gives you.

Things to know:

- **It is open to everyone.** Anyone with the address can use the app and see or change what is in it. Do not upload real customer data.
- **Data is temporary** on the free plan. Migrations, uploads and history are lost whenever the service restarts, redeploys or sleeps. The samples are loaded again each time.
- **It sleeps** after 15 minutes without visitors. The next visit takes about a minute.

## Tests

```powershell
cd backend
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest
```

The 97 tests use temporary databases, so they do not touch your data.

| File | What it covers |
|---|---|
| `test_migration.py` | Approval, dry run, execution, retry, crash recovery, reconciliation, rollback |
| `test_engine.py` | The nine conversions, validation and duplicate rules |
| `test_agent.py` | Trained model, planner tools, offline use, no keys or passwords |
| `test_datasets.py` | CSV uploads and bad files |
| `test_samples.py` | Every sample dataset, from plan to rollback |
| `test_web.py` | Health check and serving the interface |

The main requirements and the tests that prove them:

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
| Trained model accuracy | `test_saved_model_is_accurate_on_names_it_never_saw` |
| No API clients, keys or passwords | `test_project_has_no_api_clients_keys_or_passwords` |

To check the interface, run `npm run lint` and `npm run build` in `frontend`.

## Troubleshooting

| Problem | What to do |
|---|---|
| "Cannot reach the server" or "The server is unavailable" | Start the backend and keep its terminal open. |
| Port 5173 or 8000 is already in use | The app may already be running. Close the other copy first. |
| *Generate plan* is greyed out | Another plan is being generated. |
| The model picks a wrong column | Change the source field in the workbench and save a new version. |
| A plan cannot be approved | Fix the errors marked in the workbench, usually a required field with no mapping. |
| Every record is rejected as a duplicate | Those customers are already in the target. Choose other data, or roll back the migration that added them. |

## Limits

- One source dataset at a time, with up to 1,000 records.
- One fixed target table. The app does not connect to production or cloud databases.
- Only the nine conversions above; no custom code.
- There are no user accounts. *Acting as* is a name typed by the user, recorded for the audit history but not verified. Anyone who can open the app can use it.

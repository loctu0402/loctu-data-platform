# Google Cloud: the client's files, the ops sheet and the legacy platform

## What it is for

One Google Cloud project plays the client's side: a bucket holds the wallet and app files, and a Google Sheet holds the targets and ratings of the ops team. A second project holds the legacy platform that is being replaced. Every script signs in as one service account. Owner: @loctu0402.

## The flow

```mermaid
flowchart LR
    generate["generate.py<br/>plays the client"] -->|writes| bucket[("Bucket<br/>wallet and app files")]
    generate -->|writes| sheet["Ops sheet<br/>two tabs"]
    bucket -->|"load_raw.py reads"| raw[("RAW in Snowflake")]
    sheet -->|"fetch_sheets.py reads"| landing["Landing folder<br/>one snapshot per tab and day"]
    landing -->|"load_raw.py reads"| raw
    account(["Service account pipeline<br/>one key file"]) -.->|"role on the bucket"| bucket
    account -.->|"shared as Editor"| sheet
```

A solid arrow is data. A dotted arrow is a right of the service account.

## The parts

| Part | In plain words | What connects it |
|---|---|---|
| Project | The client's office | It sits under "No organization", and the billing account lists it |
| APIs: Google Sheets, Google Drive, BigQuery | The doors of the office that are unlocked | Switched on in this project, one by one |
| Bucket | The filing room | `PLATFORM_FILES_ROOT` is `gs://<bucket>/files`, with no slash at the end |
| Service account `pipeline` | The employee | The identity every script signs in as. It has no role on the project |
| Key file | The employee's badge | `GOOGLE_APPLICATION_CREDENTIALS` is the path to the file, never its content |
| Role on the bucket, share on the sheet | The doors the badge opens | Storage Object Admin on this one bucket. The sheet is shared with the account's email as Editor |
| Ops sheet | The notebook of the ops team | `PLATFORM_OPS_SHEET_ID` is the part of its address between `/d/` and `/edit` |
| Airflow on the machine | The one who carries the badge to work each night | The key is `google.json` in the keys folder, read-only inside the container. Designed: no machine exists yet |

Every right has three parts: who, may do what, on what. Two doors must both be open: the API is on in the project, and the account has a right on the item. A bucket gives that right through IAM. A sheet gives it through Share, as to a person, so each new sheet is shared again.

## How it was created

By hand in the Google Cloud console on 2027-01-02, in this order:

| Step | Setting | Why |
|---|---|---|
| 1 | A project under "No organization" | An organization created on or after 2024-05-03 forbids service account keys by default. The place of a project cannot be changed later |
| 2 | Billing, Account management: the project is listed | The bucket needs a project with billing |
| 3 | The three APIs above, switched on | A call to an API that is off is refused, whatever the rights |
| 4 | A bucket in one region, `asia-southeast1`, with public access prevented | Nothing in it is public, and one region is enough for a demo |
| 5 | The service account `pipeline`, with no role on the project | It gets rights on single items only |
| 6 | Bucket, Permissions, Grant access: Storage Object Admin for the account | It reads and writes files of this bucket and of no other |
| 7 | A JSON key, saved in a folder outside every repository | A key in a repository is a leaked key |
| 8 | A sheet with the tabs `monthly_targets` and `trailing_4w_rating`, shared with the account as Editor | `generate.py` writes both tabs |

The key does not expire. That is accepted for a short demo. Delete the key when the demo ends.

## The sheet connector

No vendor connector exists. One function opens the sheet:

```python
# ingestion/sources.py
def open_ops_book(sheet_id, scopes=gspread.auth.DEFAULT_SCOPES):
    key_file = os.environ["GOOGLE_APPLICATION_CREDENTIALS"]
    return gspread.service_account(filename=key_file, scopes=scopes).open_by_key(sheet_id)
```

Notice that the code names no role. The rights sit on Google's side, in the share of the sheet. Two scripts use this one door: `generate.py` opens it with write scope and plays the ops team, and `fetch_sheets.py` opens it with `READONLY_SCOPES` and is the connector.

Each night:

1. The step `fetch_ops` of `platform_daily` runs `fetch_sheets.py --as-of <day>`.
2. It reads both tabs and checks both before it writes anything.
3. It writes one JSON snapshot per tab and day into the landing folder. A rerun for the same day keeps the snapshot, and `--refetch` writes a new one beside it.
4. `load_raw` loads the snapshots into `RAW.OPS.MONTHLY_TARGETS` and `RAW.OPS.TRAILING_4W_RATING`, and dbt reads them from there.

The contract is the tab names and header names in `COLUMNS`:

```python
# ingestion/fetch_sheets.py
COLUMNS = {
    "monthly_targets": ("month", "kitchen_id", "platform", "target_orders", "target_net_revenue"),
    "trailing_4w_rating": ("week_start", "kitchen_id", "rated_deliveries", "avg_rating"),
}
```

A missing column, a blank header cell or a tab without a data row stops the run with exit code 2 and a log line that starts with `tab`.

The tab `monthly_targets` is typed by people, so its cells arrive as text in more than one form: `01/12/2026` beside `2026-12-01`, `443,270,000` beside `4.432700E+08`, `Aggregator B` beside `aggregator_b`, a row entered twice, a blank row. The connector does not repair anything. `RAW.OPS.MONTHLY_TARGETS` keeps every cell as text, and the staging model reads it:

```sql
# dbt/models/silver/ops/stg_ops__monthly_targets.sql
        replace(lower(trim(platform)), ' ', '_') as platform,
        cast(try_cast(replace(trim(target_orders), ',', '') as double) as bigint) as target_orders,
    where trim(kitchen_id) != ''
```

Notice `try_cast`: a cell that holds no number or date becomes null and does not stop the load. The not-null tests of the model then fail and name the column, so the wrong cell is found before a report reads it. The repair sits in staging and not in the connector, so raw stays a true copy of the sheet and a new way of typing a value is one line of SQL with a test.

| Change | What to do |
|---|---|
| A new month or week of values | Edit the sheet only |
| A tab or a used column is renamed | Put the name back, or change `COLUMNS` and the models that read it in one pull request |
| Another sheet file | Share it with the service account, as Viewer if it is only read, then set `PLATFORM_OPS_SHEET_ID` on the laptop and on the machine |
| A new key | Create the new one, replace the file on each machine, run `fetch_sheets.py`, then delete the old key |
| A cell in a form staging cannot read, which fails a not-null test of `stg_ops__monthly_targets` | Correct the cell in the sheet, then `--refetch`. A form that will come back gets a line in the staging model and a case in its test |
| The right shape with wrong values, already fetched | `--refetch`, as [alerts.md](../alerts.md#platform_daily) says under `fetch_ops` |

Two traps. In this demo `generate.py` clears a tab and writes it again when the values differ, so values typed by hand in the two tabs are lost at its next run. It writes `monthly_targets` with the faults named above on purpose, at fixed rows. And `source_freshness` does not notice an old sheet: the tests `assert_open_kitchens_have_a_target` and `assert_ops_rating_is_recent` do.

## How to check it

Seen on 2027-01-02 from a laptop, with the key and without a write: the account may list, read, create and delete objects of the bucket, and it opens the sheet and finds both tabs.

Not seen yet: a write to the sheet and a run of `fetch_sheets.py` against the real sheet. The check of BigQuery is under [The legacy project](#the-legacy-project).

The everyday check is the connector itself, with `.env` loaded:

```bash
python ingestion/fetch_sheets.py --as-of 2027-01-02 --root <a scratch folder>
```

It prints one line per tab, `ops_<tab>: wrote <path>`.

## When it fails

None of these has been seen yet. They follow from the two doors above.

| What you see | What it means |
|---|---|
| A `403` that names an API | The API is off in the project. Switch it on |
| A `403` or "not found" on the sheet or the bucket | The account has no right on that item. Share the sheet, or grant the role on the bucket |
| `tab ... lacks column ...`, exit code 2 | The sheet changed its shape. See the table above |
| The console refuses to create a key | The project sits in an organization that forbids keys. It cannot be moved: make a new project under "No organization" |

## The legacy project

The platform that is being replaced runs in a second project: BigQuery holds its datasets, and one small machine runs its Airflow. It is a project of its own, so the legacy side is shut down after the migration by closing that project, and the source stays.

```mermaid
flowchart LR
    laptop["Laptop"] -->|"gcloud compute ssh"| machine["Legacy machine<br/>Airflow"]
    machine -->|"runs the legacy SQL"| warehouse[("BigQuery<br/>legacy datasets")]
    warehouse -->|"export_history.py and parity.py read"| target[("Snowflake")]
    account(["Service account pipeline<br/>of the source project"]) -.->|"Data Editor and Job User"| warehouse
```

| Part | In plain words | What connects it |
|---|---|---|
| Second project | A second office | Under "No organization", with the Compute Engine and BigQuery APIs on. `GCP_PROJECT_ID` names it |
| The same service account | One badge, two offices | The account of the source project is granted here at project level. BigQuery Data Editor creates datasets and writes tables, and BigQuery Job User runs queries |
| The machine | The desk where the old pipeline runs | Reached with `gcloud compute ssh`. It holds a clone of the legacy repository and the key file. Airflow is not installed yet |

One function opens BigQuery:

```python
# tools/bq.py
def connect():
    return bigquery.Client(project=os.environ["GCP_PROJECT_ID"])
```

Notice that the code names no key. The client finds one by itself, in this order: the file named by `GOOGLE_APPLICATION_CREDENTIALS`, then the file that `gcloud auth application-default login` wrote, then the service account of the machine it runs on. So that variable decides who a query runs as.

| Who runs | Signs in as |
|---|---|
| Python with a key file named in the code | The service account of that file |
| Python with no file named, as `tools/bq.py` | `GOOGLE_APPLICATION_CREDENTIALS`, else the file of `gcloud auth application-default login` |
| `gcloud` and `bq` | The gcloud configuration in use |

On a laptop that also holds other Google accounts, keep this project in a configuration of its own and name it on every command:

```bash
gcloud config configurations create <name> --no-activate
gcloud auth login --configuration=<name>
gcloud config set project <legacy project> --configuration=<name>
```

Do not run `gcloud auth application-default login` for this project. The file it writes has one fixed place per user, so it would replace the sign-in of the other work.

The machine, created by hand on 2027-01-02:

| Setting | Value | Why |
|---|---|---|
| Machine type | `e2-medium`, 4 GB of memory, Standard provisioning | The heavy SQL runs in BigQuery, Airflow needs the memory, and a Standard machine is not reclaimed |
| System | Ubuntu 24.04 LTS, 20 GB balanced disk | It ships Python 3.12, which the legacy Airflow uses |
| Zone | `asia-southeast1-b` | The region of the bucket |
| Firewall | The default: SSH from every address, no HTTP rule | No port of Airflow is open to the internet |
| Cost | About 31 USD a month on the console's estimate, paid from the trial credit | It stops itself 3 hours after each start, as set below. A stopped machine still costs its disk |

The machine runs with no service account since 2027-01-02, so only the key file gives a right on it. It was created with the Compute Engine default service account and the default access scopes, and the IAM page of the project lists that account with the role Editor. After the change `gcloud compute instances describe` shows no service account.

The machine stops itself 3 hours after each start, so a forgotten machine does not spend the trial credit. The limit is set while the machine is stopped:

```bash
gcloud compute instances set-scheduling <machine> --zone=asia-southeast1-b --configuration=<name> --max-run-duration=3h --instance-termination-action=STOP
```

Before a run that must last a night, stop the machine, clear the limit and start it again. Set the limit again after that run:

```bash
gcloud compute instances set-scheduling <machine> --zone=asia-southeast1-b --configuration=<name> --clear-max-run-duration --clear-instance-termination-action
```

Sign in to the machine:

```bash
gcloud compute ssh <machine> --zone=asia-southeast1-b --configuration=<name> --ssh-key-file=<key file of this project>
```

gcloud makes the key pair when the file is missing and adds the public half to the metadata of the project. The key is one of its own for this project, so a leaked key opens this machine only. Seen on 2027-01-02: the sign-in works. The external address changes at each start, so the client asks about the host again. Compare the fingerprint it shows with the one of the last sign-in: it stays the same.

On the machine on 2027-01-02: git, rsync and the Python venv package are installed, and the public legacy repository is cloned with no GitHub key. The key file was copied with `gcloud compute scp` and has mode 600. `.env` holds the four names of the data side, and the names of the mail side wait for the app password. Airflow is not installed and no script has run.

The rights of the account are checked with its key and not with a person's sign-in. A person is Owner of the project, so a query run as a person proves nothing about the account:

```python
client = bigquery.Client.from_service_account_json(key_file, project=project)
job = client.query("select 1 as answer", location="asia-southeast1")
```

Seen on 2027-01-02: the answer is 1 with 0 bytes billed, which shows that the API is on and that the account may run a query. Not seen yet: that it may create a dataset. The first run of the legacy scripts shows that.

## Vendor pages read

- 2027-01-02, https://cloud.google.com/resource-manager/docs/secure-by-default-organizations: the security baseline constraints are enforced for organizations created on or after 2024-05-03, and "Disable service account key creation" is one of them. The page does not speak of a project without an organization. Seen the same day: under "No organization" the key could be created.
- 2027-01-02, https://cloud.google.com/iam/docs/service-account-creds: a user-managed service account key never expires by default.
- 2027-01-02, https://cloud.google.com/docs/authentication/application-default-credentials: the order in which a client library looks for credentials, and the one place of the file that `gcloud auth application-default login` writes.
- 2027-01-02, https://cloud.google.com/sdk/gcloud/reference/config/configurations/create and https://cloud.google.com/sdk/gcloud/reference: `--no-activate`, and `--configuration` as a flag of every command.
- 2027-01-02, https://cloud.google.com/sdk/gcloud/reference/compute/ssh: `--ssh-key-file`, the key pair made when it is missing, and the public key in the metadata of the project.
- 2027-01-02, https://cloud.google.com/bigquery/docs/access-control: BigQuery Data Editor at project level may create datasets, and BigQuery Job User may run queries.
- 2027-01-02, https://cloud.google.com/compute/docs/access/service-accounts and https://cloud.google.com/compute/docs/general-purpose-machines: the default service account might be granted Editor, depending on the organization policy, and `e2-medium` has 4 GB of memory.
- 2027-01-02, https://cloud.google.com/sdk/gcloud/reference/compute/instances/set-scheduling and https://cloud.google.com/compute/docs/instances/limit-vm-runtime: `--max-run-duration`, `--instance-termination-action=STOP` and the two `--clear` flags, set on a stopped machine only, and the run time is counted from the latest start.
- 2027-01-02, https://cloud.google.com/compute/docs/instances/stop-start-instance: a stopped machine still incurs charges for its disks.

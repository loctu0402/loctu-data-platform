# Google Cloud: the client's files and the ops sheet

## What it is for

One Google Cloud project plays the client's side: a bucket holds the wallet and app files, and a Google Sheet holds the targets and ratings of the ops team. Every script signs in as one service account. Owner: @loctu0402.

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

| Change | What to do |
|---|---|
| A new month or week of values | Edit the sheet only |
| A tab or a used column is renamed | Put the name back, or change `COLUMNS` and the models that read it in one pull request |
| Another sheet file | Share it with the service account, as Viewer if it is only read, then set `PLATFORM_OPS_SHEET_ID` on the laptop and on the machine |
| A new key | Create the new one, replace the file on each machine, run `fetch_sheets.py`, then delete the old key |
| The right shape with wrong values, already fetched | `--refetch`, as [alerts.md](../alerts.md#platform_daily) says under `fetch_ops` |

Two traps. In this demo `generate.py` clears a tab and writes it again when the values differ, so values typed by hand in the two tabs are lost at its next run. And `source_freshness` does not notice an old sheet: the tests `assert_open_kitchens_have_a_target` and `assert_ops_rating_is_recent` do.

## How to check it

Seen on 2027-01-02 from a laptop, with the key and without a write: the account may list, read, create and delete objects of the bucket, and it opens the sheet and finds both tabs.

Not seen yet: a write to the sheet, a run of `fetch_sheets.py` against the real sheet, and anything on BigQuery.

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

## Planned, not created

A second project for the legacy platform, with BigQuery and a small machine, and the variable `GCP_PROJECT_ID`. Its rows are added here when it exists.

## Vendor pages read

- 2027-01-02, https://cloud.google.com/resource-manager/docs/secure-by-default-organizations: the security baseline constraints are enforced for organizations created on or after 2024-05-03, and "Disable service account key creation" is one of them. The page does not speak of a project without an organization. Seen the same day: under "No organization" the key could be created.
- 2027-01-02, https://cloud.google.com/iam/docs/service-account-creds: a user-managed service account key never expires by default.

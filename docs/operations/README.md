# Operations: what was set up, how, and how to check it

These pages are for the people who run the platform. The knowledge base under `kb/` says what the data means. These pages say which accounts and services exist, which settings were made by hand, and how to see that each one still works.

A step that a script or a workflow can do is in the repo as code, and the page names the file. A step that only a console can do is written here, with the setting, the date and the check that passed. A page never holds a secret value, a project id or an address: it gives the name of the variable or of the item that holds it.

## Pages

| Page | What it covers |
|---|---|
| [google-cloud.md](google-cloud.md) | The client's files and the ops sheet: the project, the bucket, the service account with its key, and the sheet connector. The legacy project: BigQuery, its machine and who signs in how |
| [supabase.md](supabase.md) | The source database: the project, the schema, the REST switch and the GitHub integration that applies `supabase/migrations/` |
| [mcp.md](mcp.md) | The two MCP servers: the one this project defines on Snowflake for business questions, and the vendor's server on the source project for developers |
| [secrets.md](secrets.md) | Where each kind of secret lives, by who reads it |

## Recorded elsewhere in the repo

| Platform | Where its setup is |
|---|---|
| Snowflake | The scripts `snowflake/setup/01` to `08`, and "Snowflake setup" in the [README](../../README.md#snowflake-setup) |
| The VM, the image and the stack | `ops/`, and "The image and the stack" in [architecture.md](../architecture.md#the-image-and-the-stack) |
| CI and deploy | `.github/workflows/`, and "Deploy" in the [README](../../README.md#deploy) |
| Alerts | [alerts.md](../alerts.md) |
| Cutover | [migration/cutover.md](../../migration/cutover.md) |

## Accounts

One row per account, added on the day the account is opened.

| Account | Plan | Ends | Opened | Fills |
|---|---|---|---|---|
| Supabase, the source project | Free | No end date. A project pauses after a week without activity | 2027-01-02 | `PLATFORM_PG_DSN`, `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY` |
| Bitwarden, the password manager | Free | No end date | 2027-01-02 | No variable. It holds the logins of the people |
| Google Cloud, the project of the client's side and the legacy project | Free trial | 2027-04-03 | 2027-01-02 | `PLATFORM_FILES_ROOT`, `PLATFORM_OPS_SHEET_ID`, `GOOGLE_APPLICATION_CREDENTIALS`, `GCP_PROJECT_ID` |

## When you set something up

1. If a script or a workflow can do the step, add it to the repo and name it on the page.
2. If only a console can do it, write the setting, the date and the check on the page of that platform. A new platform gets a page of its own in the form below.
3. Add the account to the table above.
4. Save the login in the password manager on the same day, as [secrets.md](secrets.md) says.

## The form of a page

A reader who is new to the platform should see how the parts connect before reading a setting. [google-cloud.md](google-cloud.md) is the first page in this form, and the older pages move to it when they next change.

1. What it is for, in one or two lines, with the owner.
2. The flow, as a Mermaid chart in the page. GitHub draws it, and a pull request shows its change as text.
3. The parts, as a table: each part, what it is in plain words, and what connects it.
4. How it was created and the settings made by hand, each with its reason and its date.
5. The lines of code that matter, each with one sentence on what to notice. A quoted block starts with a comment that names its file, such as `# ingestion/sources.py`, and a test fails when a quoted line is no longer in that file.
6. How to check it, how to maintain it and what to do when it fails.
7. The vendor pages that were read, with the date.

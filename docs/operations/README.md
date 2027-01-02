# Operations: what was set up, how, and how to check it

These pages are for the people who run the platform. The knowledge base under `kb/` says what the data means. These pages say which accounts and services exist, which settings were made by hand, and how to see that each one still works.

A step that a script or a workflow can do is in the repo as code, and the page names the file. A step that only a console can do is written here, with the setting, the date and the check that passed. A page never holds a secret value, a project id or an address: it gives the name of the variable or of the item that holds it.

## Pages

| Page | What it covers |
|---|---|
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

## When you set something up

1. If a script or a workflow can do the step, add it to the repo and name it on the page.
2. If only a console can do it, write the setting, the date and the check on the page of that platform. A new platform gets a page of its own with these parts: what it is for, how it was created, settings made by hand, how to use it, how to check it, what to do when it fails, the owner, and the vendor pages that were read.
3. Add the account to the table above.
4. Save the login in the password manager on the same day, as [secrets.md](secrets.md) says.

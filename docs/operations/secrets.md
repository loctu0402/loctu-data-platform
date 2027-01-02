# Secrets: one home per reader

A secret has three kinds of reader: a person, a job in CI and code on the machine. Each has one home. No secret value is in the repo, in a chat message, in a page of these docs or in a command line.

| Reader | Home | Why it is trusted | State |
|---|---|---|---|
| People | Bitwarden, a password manager. One folder for this project, one login item per service with its website | The vault is encrypted on the person's device, and the vendor stores what it cannot read. It does see the account email and the device | In use since 2027-01-02 |
| CI | GitHub secrets, and OIDC from GitHub to Azure. [architecture.md](../architecture.md#deploy) lists each name | No cloud key is stored. GitHub masks a secret in the public job log | In the repo. No secret is set yet |
| Code on the machine | `ops/compose/.env`, and a keys folder with mode 700 and each file 400. [architecture.md](../architecture.md#the-image-and-the-stack) has the commands | Only the user of the image reads the key files | In the repo. First used when the machine exists |
| Local development | `.env` at the root of the checkout, ignored by git. `.env.example` holds the names and no value | Plain text without a record of who read it, so the key of the production writer is never put on a laptop | In the repo |

## Rules for people

- A login is saved in the password manager on the day the account is opened. An account opened through Google or GitHub sign-in has no password to save.
- A passkey kept in the password manager is the second step of a cloud sign-in where the service takes one, and an authenticator app stays as the backup. Password and passkey then sit in one manager, so the manager itself must have a second step of its own.
- A password is handed to another person with an expiring link of the password manager, never in a chat message or an email.
- The vault locks after 15 minutes without use.
- Whoever creates an account types its secrets. A coding agent never reads or types one.

## What holds what

| Secret | People | Code |
|---|---|---|
| The password of the source database | The password manager, in the folder of this project | Inside `PLATFORM_PG_DSN`: in `.env` on a laptop, and in the file `platform_pg_dsn` of the keys folder on the machine |
| The key of the Google service account | Not in the password manager. A lost key is replaced by a new one, as [google-cloud.md](google-cloud.md#the-sheet-connector) says | A JSON file in a folder outside every repository on a laptop, and `google.json` in the keys folder on the machine. `GOOGLE_APPLICATION_CREDENTIALS` holds its path |

A row is added here when a secret is created. The names of the variables are in `.env.example` and `ops/compose/.env.example`.

## Planned, not built

A cloud vault for the code on the machine: the machine would read its secrets at start with its own identity, so that nobody types one on it and every read is recorded. Until then the two files above are the home.

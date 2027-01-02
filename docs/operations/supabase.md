# Supabase: the source database

## What it is for

One Postgres database plays the client's application database. It holds the three kitchen tables and one row that says through which day the sources are complete. The generator writes synthetic rows into it, Fivetran copies them to `RAW`, and the legacy loader reads them whole. Owner: @loctu0402.

## How it was created

By hand in the Supabase console on 2027-01-02: one organization and one project on the Free plan, in the region Southeast Asia (Singapore). A free project pauses after a week without activity. When a run cannot connect, look at the project page first and restore the project.

Nothing in the project is worth more than the repo: its tables come from `supabase/migrations/` and its rows from `make sources`.

The platform is treated as an application. A change of the database structure is a commit: a file in a pull request, applied by the integration after the merge. The first load in the table below is the one time a statement was typed by hand.

| A statement typed in the console | A migration file |
|---|---|
| Only the person who typed it has seen the change | The change is reviewed in a pull request, like code |
| Nobody can say which state the database is in | `supabase_migrations.schema_migrations` records which file has run |
| Rebuilding the database means remembering each statement | Running the files in file-name order gives the same structure |
| A test database and the project drift apart | CI applies the same files to a Postgres of its own before the merge |

## Settings made by hand

| Setting | Where in the console | Value | Why |
|---|---|---|---|
| Connection string | Connect, session pooler | Port 5432, database `postgres`. It goes into `PLATFORM_PG_DSN` | The generator and the loaders keep a session open |
| Schema, first time only | SQL editor | The two files of `supabase/migrations/`, pasted in file-name order on 2027-01-02 | The integration below was connected after the project was created. From then on the SQL editor changes nothing |
| REST access to the schema | Integrations, Data API, Settings, Exposed schemas | `kitchen` ticked | Without it every REST call answers `406` with `PGRST106`, whatever the policies say |
| GitHub integration | Project Settings, Integrations | This repository, working directory `.`, production branch `main`, "Deploy to production" on | A merge to `main` applies the new files of `supabase/migrations/`. The Free plan offers this switch. Branching asks for a paid plan and is off |

The integration was connected on 2027-01-02. No deploy has run yet: connecting started none, and the first one is expected on the next push to `main`. Until then the project page lists no migration, because the SQL editor writes no history.

## How to use it

- A change of schema is a new file in `supabase/migrations/` in a pull request. [architecture.md](../architecture.md#a-schema-change-of-the-source) has the steps and the order after the merge.
- Rows come from `make sources AS_OF=YYYY-MM-DD`, as the [README](../../README.md#the-clients-sources) says.
- To look at the schema or at the applied migrations without the console, use the developer entry in [mcp.md](mcp.md).

## How to check it

The REST switch and the policies, with the two variables loaded from `.env`:

```bash
curl -i "$SUPABASE_URL/rest/v1/kitchens" -H "apikey: $SUPABASE_PUBLISHABLE_KEY" -H "Authorization: Bearer $SUPABASE_PUBLISHABLE_KEY" -H "Accept-Profile: kitchen"
curl -i "$SUPABASE_URL/rest/v1/orders" -H "apikey: $SUPABASE_PUBLISHABLE_KEY" -H "Authorization: Bearer $SUPABASE_PUBLISHABLE_KEY" -H "Accept-Profile: kitchen"
```

Seen on 2027-01-02: the first call answers `200` with `[]` while the table is empty, and the second is refused with `401` and the PostgREST error `42501`. If the second call also answers `200`, the grant is too wide: stop and close it.

Row level security, in the SQL editor:

```sql
select tablename, rowsecurity from pg_tables where schemaname = 'kitchen';
select tablename, policyname, roles from pg_policies where schemaname = 'kitchen';
```

Seen on 2027-01-02: `rowsecurity` is true for the three tables, and the one policy is `anon_reads_kitchens` on `kitchens`.

A deploy of the integration: the project page shows the repository and the last migration. The MCP entry gives the same answer with `list_migrations`.

## When a deploy fails

Stop and keep the text of the error. Do not run `supabase migration repair` and do not fix the table in the SQL editor before the owner has decided: both change the history of applied migrations, and a change made in the editor is outside it.

## Vendor pages read

- 2027-01-02, https://supabase.com/docs/guides/deployment/branching/github-integration: with "Deploy to production" on, a push or merge to the production branch applies the new files of `supabase/migrations`.
- 2027-01-02, https://supabase.com/docs/guides/deployment/database-migrations: applied migrations are tracked in `supabase_migrations.schema_migrations`, and a change made in the SQL editor bypasses that history.

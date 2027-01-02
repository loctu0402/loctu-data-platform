# MCP servers: one this project defines, one it uses

The project has two MCP servers with two different jobs. A business question goes to Snowflake, where masking, row access and the one definition of a metric live. A question about the source schema goes to the vendor's server on the source project, which holds raw phone numbers and no row rules and is therefore for developers only.

| | Snowflake: this project defines the server | Supabase: this project uses the vendor's server |
|---|---|---|
| For | The analyst, the PII reader and the kitchen partner | The developers and their coding agent |
| Job | Answers business questions on gold | Shows the source schema and the migrations that were applied |
| Tools | `run_sql`, one select statement | List tables, list extensions, list migrations, execute SQL, search docs |
| Permissions | Each statement runs in the role of the person who signed in, so the masking policy and the row access policy apply | SQL runs as a read-only Postgres user. The tool that applies a migration is not offered |
| Points to | The semantic views `KITCHEN_REVENUE` and `LOAD_HEALTH` in `ANALYTICS.SEMANTIC` | One source project, named by the parameter `project_ref` of the address |
| Sign-in | OAuth with the person's own account | OAuth in the browser with a personal account. No database password and no token |
| Limits | Read-only, 30 seconds per statement, warehouse `PLATFORM_MCP_WH` | `read_only=true`, `features=database,docs`, and the person approves each call |
| Defined in | `snowflake/setup/08_semantic_view.sql`, with the grants to the three persona roles | One command on the developer's machine, below. The limits are parameters of the address |
| Client entry | `plugin/kitchen-analytics/.mcp.json`, with the account read from the environment | In the developer's own settings, not in the repo |
| State | In the repo. Not created on an account yet | Connected on 2027-01-02 |

Owner of both: @loctu0402.

## The Snowflake server

[architecture.md](../architecture.md#access) has its design, its limits and the two steps that are still missing before the plugin can sign a person in. The [README](../../README.md#the-analyst-plugin) says how a person installs the plugin.

## The Supabase server

### How to add it

```bash
claude mcp add --transport http --scope user supabase-kitchen-source "https://mcp.supabase.com/mcp?project_ref=<project ref>&read_only=true&features=database,docs"
```

Then run `/mcp` inside Claude Code and sign in through the browser. On the consent page, check the account and the organization before you accept: a machine can hold entries for more than one Supabase account.

The project ref is the first part of the project's address. It is an account id, so it stays out of the repo, and the entry has user scope for the same reason. A project entry in `.mcp.json` was not taken: it would offer every clone a server that only the members of one project can sign in to.

### What each setting does

| Setting | Effect |
|---|---|
| `project_ref` | The entry reaches one project, and the tools that manage the account are off |
| `read_only=true` | SQL runs as a read-only Postgres user |
| `features=database,docs` | Only the database tools and the search of the vendor's documentation are offered |
| No `skip_elicitations` | The person confirms each call. Rows returned by SQL can hold text that reads like an instruction, so the person reads the SQL first |

The entry is for looking. A schema change still goes through a pull request with a file in `supabase/migrations/`: a migration applied from a client would bypass the review and the tests, the same as a change typed into the SQL editor.

### How to check it

```bash
claude mcp get supabase-kitchen-source
```

Seen on 2027-01-02: the entry is connected, with user scope and the three parameters in its address. The client lists five tools, and the one that applies a migration is not among them. The request "list the tables in schema kitchen" returned `kitchen.kitchens`, `kitchen.orders` and `kitchen.deliveries`, with row level security on all three.

After a schema change is merged, `list_migrations` shows the new file and `list_tables` shows the new column.

## Vendor pages read

- 2027-01-02, https://supabase.com/docs/guides/ai-tools/mcp: the address of the hosted server, sign-in through the browser without a personal access token, the parameters `project_ref`, `read_only`, `features` and `skip_elicitations`, and the advice to keep manual approval on and not to point the server at production data. The page does not say whether read-only mode withholds the tool that applies a migration.
- 2027-01-02, https://code.claude.com/docs/en/mcp: `claude mcp add --transport http <name> <url>`, the scopes local, project and user, `claude mcp get <name>`, and sign-in to an OAuth server with `/mcp`.

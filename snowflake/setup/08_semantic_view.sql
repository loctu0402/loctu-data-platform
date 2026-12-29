use role PLATFORM_TRANSFORMER;

create schema if not exists ANALYTICS.SEMANTIC;

create or replace mcp server ANALYTICS.SEMANTIC.PLATFORM_MCP from specification $$
tools:
  - name: "run_sql"
    type: "SYSTEM_EXECUTE_SQL"
    title: "Read-only SQL"
    description: "Runs one select statement as the person who signed in. Read the semantic view ANALYTICS.SEMANTIC.KITCHEN_REVENUE only, with a metric the view defines. If no metric fits, say so and give no number. Rates come from summed numerators over summed denominators. Never average a daily rate. Every answer names the metric, the period, the denominator for any rate, the date the data runs through, the tables it read and the filters it applied."
    config:
      read_only: true
      query_timeout: 30
      warehouse: "PLATFORM_MCP_WH"
$$;

use role securityadmin;

grant usage on schema ANALYTICS.SEMANTIC to role PLATFORM_ANALYST;
grant usage on schema ANALYTICS.SEMANTIC to role PLATFORM_PII_READER;
grant usage on schema ANALYTICS.SEMANTIC to role PLATFORM_KITCHEN_PARTNER;

grant usage on mcp server ANALYTICS.SEMANTIC.PLATFORM_MCP to role PLATFORM_ANALYST;
grant usage on mcp server ANALYTICS.SEMANTIC.PLATFORM_MCP to role PLATFORM_PII_READER;
grant usage on mcp server ANALYTICS.SEMANTIC.PLATFORM_MCP to role PLATFORM_KITCHEN_PARTNER;

grant select on future semantic views in schema ANALYTICS.SEMANTIC to role PLATFORM_ANALYST;
grant select on future semantic views in schema ANALYTICS.SEMANTIC to role PLATFORM_PII_READER;
grant select on future semantic views in schema ANALYTICS.SEMANTIC to role PLATFORM_KITCHEN_PARTNER;

use role accountadmin;

revoke database role SNOWFLAKE.CORTEX_USER from role PUBLIC;

call SNOWFLAKE.LOCAL.REVOKE_FROM_PUBLIC_APPLICATION_ROLE('APP_ROLE', 'CORTEX-MODEL-ROLE-ALL');
alter account set CORTEX_MODELS_ALLOWLIST = 'None';

grant database role SNOWFLAKE.CORTEX_AGENT_USER to role PLATFORM_ANALYST;
grant database role SNOWFLAKE.CORTEX_AGENT_USER to role PLATFORM_PII_READER;
grant database role SNOWFLAKE.CORTEX_AGENT_USER to role PLATFORM_KITCHEN_PARTNER;

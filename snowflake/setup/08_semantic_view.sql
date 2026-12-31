use role PLATFORM_TRANSFORMER;

create schema if not exists ANALYTICS.SEMANTIC;

create or replace mcp server ANALYTICS.SEMANTIC.PLATFORM_MCP from specification $$
tools:
  - name: "run_sql"
    type: "SYSTEM_EXECUTE_SQL"
    title: "Read-only SQL"
    description: "Runs one select statement as the person who signed in. Read two semantic views only, with a metric the view defines: ANALYTICS.SEMANTIC.KITCHEN_REVENUE for a number about the kitchens, and ANALYTICS.SEMANTIC.LOAD_HEALTH for the days on which a source arrived short or not at all. If no metric fits, say so and give no number. Rates come from summed numerators over summed denominators. Never average a daily rate. Every answer names the metric, the period, the denominator for any rate, the date the data runs through, the tables it read and the filters it applied. Before a number, read LOAD_HEALTH for the same days and the sources kitchen_orders and kitchen_deliveries. Name every short or missing day with its source and say that the number may be understated. Say when such a day is a public holiday, and from which day the data exists when the period starts earlier."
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

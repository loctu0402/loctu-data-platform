use role PLATFORM_TRANSFORMER;

create schema if not exists ANALYTICS.GOVERNANCE;

create table if not exists ANALYTICS.GOVERNANCE.KITCHEN_ACCESS (
    role_name varchar,
    kitchen_id varchar
);

create or alter masking policy ANALYTICS.GOVERNANCE.MASK_PHONE as (val varchar) returns varchar ->
    case
        when current_role() in ('PLATFORM_PII_READER', 'PLATFORM_TRANSFORMER', 'PLATFORM_CI') then val
        else '*******' || right(val, 3)
    end;

create or alter row access policy ANALYTICS.GOVERNANCE.KITCHEN_ROWS as (kitchen_id varchar) returns boolean ->
    current_role() in ('PLATFORM_TRANSFORMER', 'PLATFORM_ANALYST', 'PLATFORM_PII_READER', 'PLATFORM_CI')
    or kitchen_id in (
        select access.kitchen_id
        from ANALYTICS.GOVERNANCE.KITCHEN_ACCESS as access
        where access.role_name = current_role()
    );

create schema if not exists ANALYTICS.GOLD;

use role PLATFORM_CI;

create schema if not exists ANALYTICS_STAGING.ANALYTICS_GOLD;

use role securityadmin;

grant apply on masking policy ANALYTICS.GOVERNANCE.MASK_PHONE to role PLATFORM_CI;
grant apply on row access policy ANALYTICS.GOVERNANCE.KITCHEN_ROWS to role PLATFORM_CI;

grant usage on warehouse PLATFORM_MCP_WH to role PLATFORM_ANALYST;
grant usage on warehouse PLATFORM_MCP_WH to role PLATFORM_PII_READER;
grant usage on warehouse PLATFORM_MCP_WH to role PLATFORM_KITCHEN_PARTNER;

grant usage on database ANALYTICS to role PLATFORM_ANALYST;
grant usage on database ANALYTICS to role PLATFORM_PII_READER;
grant usage on database ANALYTICS to role PLATFORM_KITCHEN_PARTNER;
grant usage on schema ANALYTICS.GOLD to role PLATFORM_ANALYST;
grant usage on schema ANALYTICS.GOLD to role PLATFORM_PII_READER;
grant usage on schema ANALYTICS.GOLD to role PLATFORM_KITCHEN_PARTNER;

grant usage on database ANALYTICS_STAGING to role PLATFORM_ANALYST;
grant usage on database ANALYTICS_STAGING to role PLATFORM_PII_READER;
grant usage on database ANALYTICS_STAGING to role PLATFORM_KITCHEN_PARTNER;
grant usage on schema ANALYTICS_STAGING.ANALYTICS_GOLD to role PLATFORM_ANALYST;
grant usage on schema ANALYTICS_STAGING.ANALYTICS_GOLD to role PLATFORM_PII_READER;
grant usage on schema ANALYTICS_STAGING.ANALYTICS_GOLD to role PLATFORM_KITCHEN_PARTNER;

grant role PLATFORM_ANALYST to user PLATFORM_SVC;
grant role PLATFORM_PII_READER to user PLATFORM_SVC;
grant role PLATFORM_KITCHEN_PARTNER to user PLATFORM_SVC;

use role useradmin;

create user if not exists DEMO_ANALYST
    type = person
    default_role = PLATFORM_ANALYST
    default_warehouse = PLATFORM_MCP_WH
    default_secondary_roles = ()
    statement_timeout_in_seconds = 30
    rows_per_resultset = 1000
    query_tag = 'demo_analyst';

create user if not exists DEMO_PII
    type = person
    default_role = PLATFORM_PII_READER
    default_warehouse = PLATFORM_MCP_WH
    default_secondary_roles = ()
    statement_timeout_in_seconds = 30
    rows_per_resultset = 1000
    query_tag = 'demo_pii';

create user if not exists DEMO_PARTNER_K03
    type = person
    default_role = PLATFORM_KITCHEN_PARTNER
    default_warehouse = PLATFORM_MCP_WH
    default_secondary_roles = ()
    statement_timeout_in_seconds = 30
    rows_per_resultset = 1000
    query_tag = 'demo_partner_k03';

grant role PLATFORM_ANALYST to user DEMO_ANALYST;
grant role PLATFORM_PII_READER to user DEMO_PII;
grant role PLATFORM_KITCHEN_PARTNER to user DEMO_PARTNER_K03;

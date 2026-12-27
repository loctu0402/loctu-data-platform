use role useradmin;

create role if not exists PLATFORM_LOADER;
create role if not exists PLATFORM_FIVETRAN;
create role if not exists PLATFORM_TRANSFORMER;
create role if not exists PLATFORM_CI;
create role if not exists PLATFORM_DEVELOPER;
create role if not exists PLATFORM_ANALYST;
create role if not exists PLATFORM_PII_READER;
create role if not exists PLATFORM_KITCHEN_PARTNER;

grant role PLATFORM_LOADER to role sysadmin;
grant role PLATFORM_FIVETRAN to role sysadmin;
grant role PLATFORM_TRANSFORMER to role sysadmin;
grant role PLATFORM_CI to role sysadmin;
grant role PLATFORM_DEVELOPER to role sysadmin;
grant role PLATFORM_ANALYST to role sysadmin;
grant role PLATFORM_PII_READER to role sysadmin;
grant role PLATFORM_KITCHEN_PARTNER to role sysadmin;

create user if not exists PLATFORM_SVC
    type = service
    default_role = PLATFORM_TRANSFORMER
    default_warehouse = PLATFORM_WH
    default_secondary_roles = ();

create user if not exists PLATFORM_CI_SVC
    type = service
    default_role = PLATFORM_CI
    default_warehouse = PLATFORM_WH
    default_secondary_roles = ();

create user if not exists FIVETRAN_SVC
    type = service
    default_role = PLATFORM_FIVETRAN
    default_warehouse = PLATFORM_WH
    default_secondary_roles = ();

create user if not exists SIGMA_SVC
    type = service
    default_role = PLATFORM_ANALYST
    default_warehouse = PLATFORM_MCP_WH
    default_secondary_roles = ();

grant role PLATFORM_LOADER to user PLATFORM_SVC;
grant role PLATFORM_TRANSFORMER to user PLATFORM_SVC;
grant role PLATFORM_CI to user PLATFORM_CI_SVC;
grant role PLATFORM_FIVETRAN to user FIVETRAN_SVC;
grant role PLATFORM_ANALYST to user SIGMA_SVC;

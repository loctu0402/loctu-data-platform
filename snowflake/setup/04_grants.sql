use role securityadmin;

grant usage on warehouse PLATFORM_WH to role PLATFORM_LOADER;
grant usage on warehouse PLATFORM_WH to role PLATFORM_FIVETRAN;
grant usage on warehouse PLATFORM_WH to role PLATFORM_TRANSFORMER;
grant usage on warehouse PLATFORM_WH to role PLATFORM_CI;
grant usage on warehouse PLATFORM_WH to role PLATFORM_DEVELOPER;

grant usage, create schema on database RAW to role PLATFORM_LOADER;
grant usage, create schema on database RAW to role PLATFORM_FIVETRAN;

grant usage on database RAW to role PLATFORM_TRANSFORMER;
grant usage on future schemas in database RAW to role PLATFORM_TRANSFORMER;
grant select on future tables in database RAW to role PLATFORM_TRANSFORMER;

grant usage on database RAW to role PLATFORM_CI;
grant usage on future schemas in database RAW to role PLATFORM_CI;
grant select on future tables in database RAW to role PLATFORM_CI;

grant usage on database RAW to role PLATFORM_DEVELOPER;
grant usage on future schemas in database RAW to role PLATFORM_DEVELOPER;
grant select on future tables in database RAW to role PLATFORM_DEVELOPER;

grant ownership on database ANALYTICS to role PLATFORM_TRANSFORMER copy current grants;
grant ownership on database ANALYTICS_DEV to role PLATFORM_TRANSFORMER copy current grants;
grant ownership on database ANALYTICS_CI to role PLATFORM_CI copy current grants;
grant ownership on database ANALYTICS_STAGING to role PLATFORM_CI copy current grants;

grant create database on account to role PLATFORM_TRANSFORMER;

grant usage on database ANALYTICS to role PLATFORM_CI;
grant usage on future schemas in database ANALYTICS to role PLATFORM_CI;
grant select on future tables in database ANALYTICS to role PLATFORM_CI;
grant select on future views in database ANALYTICS to role PLATFORM_CI;

grant usage, create schema on database ANALYTICS_DEV to role PLATFORM_DEVELOPER;

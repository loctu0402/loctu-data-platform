use role accountadmin;

create resource monitor if not exists PLATFORM_MONITOR with
    credit_quota = 20
    frequency = monthly
    start_timestamp = immediately
    triggers on 100 percent do suspend;

alter resource monitor PLATFORM_MONITOR set credit_quota = 20;

create resource monitor if not exists PLATFORM_MCP_MONITOR with
    credit_quota = 5
    frequency = monthly
    start_timestamp = immediately
    triggers on 100 percent do suspend;

alter resource monitor PLATFORM_MCP_MONITOR set credit_quota = 5;

alter account set resource_monitor = PLATFORM_MONITOR;
alter warehouse PLATFORM_MCP_WH set resource_monitor = PLATFORM_MCP_MONITOR;
